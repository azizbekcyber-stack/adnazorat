// Brauzer smoke testi: har sahifa render bo'ladimi, konsolda xato yo'qmi (paketsiz: o'rnatilgan Chrome, DevTools
// protokoli, Node'ning WebSocket va fetch'i).
//   node scripts/smoke.mjs [--web http://localhost:5173] [--json natija.json]
// Ochiladi: Panel, Navbat, Manbalar, Tekshirish, Tarix, Benchmark, Qonun; navbatdagi BARCHA bildirishnomalar;
// Tarix'dagi barcha natijalar; har manba profili. Sahifa xato: ushlanmagan istisno, React render xatosi
// (console.error), xato chegarasi ("Sahifani ko'rsatishda xato") yoki bo'sh sahifa. Chiqish kodi 1, agar xato bo'lsa.
import { spawn } from 'node:child_process'
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

const arg = (k, d) => {
  const i = process.argv.indexOf(k)
  return i > 0 ? process.argv[i + 1] : d
}
const WEB = arg('--web', 'http://localhost:5173')
const OUT = arg('--json', null)
const CHROME = process.env.CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
const PORT = 9300 + Math.floor(Math.random() * 500)
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

async function api(path) {
  const r = await fetch(`${WEB}${path}`)
  if (!r.ok) throw new Error(`${path}: HTTP ${r.status}`)
  return r.json()
}

async function pages() {
  const list = ['/', '/kuzatuv', '/kuzatuv?holat=hammasi', '/manbalar', '/tekshirish', '/tarix', '/benchmark', '/qonun'].map(
    (u) => ({ url: u, tur: 'sahifa' }),
  )
  const alerts = (await api('/api/monitoring/alerts?limit=1000')).bildirishnomalar
  list.push(...alerts.map((a) => ({ url: `/kuzatuv/${a.id}`, tur: 'bildirishnoma', nom: `${a.kanal} ${a.holat}` })))
  const reps = []  // the whole history, page by page (the API gives at most 100 at a time)
  for (let off = 0; ; off += 100) {
    const r = await api(`/api/reports?limit=100&offset=${off}`)
    reps.push(...r.hisobotlar)
    if (reps.length >= r.jami || !r.hisobotlar.length) break
  }
  list.push(...reps.map((r) => ({ url: `/natija/${r.id}`, tur: 'natija', nom: `${r.kirish_turi} ${r.daraja}` })))
  const sources = await api('/api/monitoring/sources')
  list.push(...sources.filter((s) => s.username).map((s) => ({ url: `/manba/${s.id}`, tur: 'profil', nom: s.nomi })))
  // feature-flag pages (.env TARMOQ=1 / KREATIV=1): only when the server has them on
  const f = (await api('/api/health')).imkoniyatlar ?? {}
  if (f.tarmoq) {
    list.push({ url: '/beruvchilar', tur: 'sahifa', nom: 'Reklama beruvchilar' })
    const net = await api('/api/tarmoq')
    list.push(...net.beruvchilar.map((b) => ({ url: `/beruvchi/${encodeURIComponent(b.id)}`, tur: 'beruvchi', nom: b.nomi })))
  }
  if (f.kreativ) {
    const k = await api('/api/kreativlar?limit=1000')
    list.push(...k.kreativlar.map((c) => ({ url: `/kreativ/${c.id}`, tur: 'kreativ', nom: `${c.soni} joylashuv` })))
  }
  return list
}

class Cdp {
  constructor(ws) {
    this.ws = ws
    this.id = 0
    this.wait = new Map()
    this.on = () => {}
    ws.addEventListener('message', (m) => {
      const msg = JSON.parse(m.data)
      if (msg.id && this.wait.has(msg.id)) {
        this.wait.get(msg.id)(msg)
        this.wait.delete(msg.id)
      } else if (msg.method) this.on(msg)
    })
  }
  send(method, params = {}) {
    const id = ++this.id
    this.ws.send(JSON.stringify({ id, method, params }))
    return new Promise((r) => this.wait.set(id, r))
  }
}

async function main() {
  const profile = mkdtempSync(join(tmpdir(), 'smoke-'))
  const flags = ['--headless=new', '--disable-gpu', `--remote-debugging-port=${PORT}`, `--user-data-dir=${profile}`,
    '--no-first-run', '--window-size=1280,1600', 'about:blank']
  // an x64 Node (Rosetta) on Apple silicon would start Chrome as x64 too: slow and unsupported -> start it native
  const native = process.platform === 'darwin' && process.arch === 'x64'
  const chrome = native ? spawn('/usr/bin/arch', ['-arm64', CHROME, ...flags], { stdio: 'ignore' }) : spawn(CHROME, flags, { stdio: 'ignore' })
  let target
  for (let i = 0; i < 150 && !target; i++) {
    await sleep(200)
    try {
      target = (await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json()).find((t) => t.type === 'page')
    } catch {
      /* Chrome hali ochilmoqda */
    }
  }
  if (!target) throw new Error('Chrome ochilmadi')
  const ws = new WebSocket(target.webSocketDebuggerUrl)
  await new Promise((r) => ws.addEventListener('open', r))
  const cdp = new Cdp(ws)
  let cur = null
  let apiDown = false // offline phase: every /api/* request answers 502 (as the Vite proxy does with the backend down)
  cdp.on = (m) => {
    if (m.method === 'Fetch.requestPaused') {
      if (apiDown) cdp.send('Fetch.fulfillRequest', { requestId: m.params.requestId, responseCode: 502, body: '' })
      else cdp.send('Fetch.continueRequest', { requestId: m.params.requestId })
      return
    }
    if (!cur) return
    if (m.method === 'Runtime.exceptionThrown') {
      const d = m.params.exceptionDetails
      cur.xatolar.push(`istisno: ${d.exception?.description?.split('\n')[0] ?? d.text}`)
    } else if (m.method === 'Runtime.consoleAPICalled' && m.params.type === 'error') {
      const text = m.params.args.map((a) => a.value ?? a.description ?? '').join(' ')
      // a React render error or our boundary's log is a failure; other console.error lines are warnings
      if (/error occurred in the <|Uncaught|Sahifani ko'rsatishda xato|TypeError|ReferenceError/.test(text))
        cur.xatolar.push(`konsol: ${text.slice(0, 200)}`)
      else cur.ogohlantirishlar.push(text.slice(0, 200))
    }
  }
  await cdp.send('Runtime.enable')
  await cdp.send('Page.enable')
  const list = process.argv.includes('--faqat-oflayn') ? [] : await pages()
  const results = []
  for (const p of list) {
    cur = { ...p, xatolar: [], ogohlantirishlar: [] }
    await cdp.send('Page.navigate', { url: 'about:blank' })
    await sleep(50)
    await cdp.send('Page.navigate', { url: `${WEB}/#${p.url}` })
    // wait until the page shows content and stays the same for a moment (data loaded)
    // a slow page (server warming up) gets up to 30 s and is reported as a warning, not as a broken page
    let last = -1
    let text = ''
    const t0 = Date.now()
    for (let i = 0; i < 120; i++) {
      await sleep(250)
      const r = await cdp.send('Runtime.evaluate', {
        expression: "(document.querySelector('main')?.innerText || '').trim()",
        returnByValue: true,
      })
      text = r.result?.result?.value ?? ''
      const loading = /Yuklanmoqda|yuklanmoqda…/.test(text)
      if (text.length > 40 && text.length === last && !loading) break
      if (i >= 39 && !loading && text.length === last) break // stable after 10 s
      last = text.length
    }
    const took = (Date.now() - t0) / 1000
    if (took > 10 && text.length >= 20) cur.ogohlantirishlar.push(`sekin yuklandi (${took.toFixed(1)} s)`)
    if (text.includes("Sahifani ko'rsatishda xato")) cur.xatolar.push('xato chegarasi ko\'rindi: ' + text.slice(0, 160))
    if (text.length < 20) cur.xatolar.push(`bo'sh sahifa (${text.length} belgi)`)
    cur.matn = text.length
    results.push(cur)
    process.stdout.write(cur.xatolar.length ? 'X' : '.')
  }
  // ---- offline phase: the server stops answering -> never the sample (fake) data, the last real data stays,
  // a banner after 3 failed requests; the server back -> the banner goes, the data reloads
  const fake = [...new Set(['Ufq TV', 'Cloud shop', 'Shirin kunlar', 'Bahor TV', 'NAMUNA MA',
    ...JSON.parse(readFileSync(new URL('../src/mock/monitoring.json', import.meta.url), 'utf-8')).manbalar.map((m) => m.nomi)])]
  const bodyText = async () =>
    (await cdp.send('Runtime.evaluate', { expression: 'document.body.innerText', returnByValue: true })).result?.result?.value ?? ''
  const trigger = () => cdp.send('Runtime.evaluate', { expression: "window.dispatchEvent(new Event('kuzatuv:yangilandi'))" })
  await cdp.send('Fetch.enable', { patterns: [{ urlPattern: '*/api/*' }] })
  const f = (await api('/api/health')).imkoniyatlar ?? {}
  const offPages = ['/', '/kuzatuv', '/manbalar', '/tarix', ...(f.tarmoq ? ['/beruvchilar'] : [])]
  const offline = []
  for (const url of offPages) {
    const row = { url, tur: 'oflayn', xatolar: [], ogohlantirishlar: [] }
    cur = row
    apiDown = false
    await cdp.send('Page.navigate', { url: 'about:blank' })
    await sleep(50)
    await cdp.send('Page.navigate', { url: `${WEB}/#${url}` })
    await sleep(3500)
    const before = await bodyText()
    apiDown = true // the server goes away while the page is open
    let banner = false
    for (let i = 0; i < 40 && !banner; i++) {
      await trigger() // the pages' own refresh (instead of waiting 15-30 s for their timers)
      await sleep(500)
      banner = (await bodyText()).includes('Server bilan aloqa uzildi')
    }
    const during = await bodyText()
    if (!banner) row.xatolar.push("aloqa uzilganda banner chiqmadi")
    for (const n of fake) if (during.includes(n)) row.xatolar.push(`uzilganda namuna ma'lumot: «${n}»`)
    if (during.length < before.length * 0.6) row.xatolar.push(`oxirgi ma'lumot yo'qoldi (${before.length} -> ${during.length} belgi)`)
    // a fresh open while the server is down: no sample data either
    await cdp.send('Page.navigate', { url: 'about:blank' })
    await sleep(50)
    await cdp.send('Page.navigate', { url: `${WEB}/#${url}` })
    await sleep(4000)
    const cold = await bodyText()
    for (const n of fake) if (cold.includes(n)) row.xatolar.push(`server o'chiq holda ochilganda namuna: «${n}»`)
    // the server comes back: the banner goes (a ping every 5 s), the page reloads by itself
    apiDown = false
    let back = false
    for (let i = 0; i < 30 && !back; i++) {
      await sleep(500)
      back = !(await bodyText()).includes('Server bilan aloqa uzildi')
    }
    if (!back) row.xatolar.push('server qaytgach banner yo\'qolmadi')
    await sleep(2500)
    const after = await bodyText()
    if (after.length < before.length * 0.6) row.xatolar.push(`server qaytgach ma'lumot yangilanmadi (${after.length} belgi)`)
    offline.push(row)
    results.push(row)
    process.stdout.write(row.xatolar.length ? 'X' : 'o')
  }
  await cdp.send('Fetch.disable')
  ws.close()
  chrome.kill()
  await sleep(300)
  rmSync(profile, { recursive: true, force: true })
  const bad = results.filter((r) => r.xatolar.length)
  const by = {}
  for (const r of results) by[r.tur] = (by[r.tur] ?? 0) + 1
  console.log(`\n\n${results.length} ta sahifa ochildi:`, by)
  for (const r of bad) console.log(`XATO ${r.url} (${r.nom ?? r.tur}):\n  - ${r.xatolar.join('\n  - ')}`)
  const warned = results.filter((r) => r.ogohlantirishlar.length)
  for (const r of warned.slice(0, 10)) console.log(`ogohlantirish ${r.url}: ${r.ogohlantirishlar[0]}`)
  console.log(bad.length ? `\n${bad.length} ta sahifada xato.` : '\nHamma sahifa xatosiz ochildi.')
  if (OUT) writeFileSync(OUT, JSON.stringify(results, null, 1))
  process.exit(bad.length ? 1 : 0)
}

main().catch((e) => {
  console.error(e)
  process.exit(2)
})
