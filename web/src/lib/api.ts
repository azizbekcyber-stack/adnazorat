// Server bilan aloqa. Faqat nisbiy manzil (/api/...): dev'da Vite proxy, demo'da server web/dist ni o'zi beradi.
import { kuzatuvHisoboti } from './kuzatuv'
import { NAMUNA_PREFIX, namunaBenchmark, namunaHisobot, namunaMeta, namunaRasm, type Meta } from './mock'
import type { Benchmark, Daraja, Health, Hisobot, KanalSkaner, Qaror, QarorHolati, TarixQator, VideoVazifa } from './types'

export class ApiXato extends Error {
  status: number
  constructor(message: string, status = 0) {
    super(message)
    this.status = status
  }
}

async function so_rov<T>(url: string, init?: RequestInit): Promise<T> {
  let res: Response
  try {
    res = await fetch(url, init)
  } catch {
    throw new ApiXato("Server bilan aloqa yo'q. Server ishga tushganini tekshiring.")
  }
  if (!res.ok) {
    let detail: unknown = null
    try {
      detail = (await res.json()).detail
    } catch {
      /* javob JSON emas */
    }
    // detail matn bo'lsa o'zbekcha, shundayligicha; ro'yxat bo'lsa maydon to'ldirilmagan.
    if (typeof detail === 'string') throw new ApiXato(detail, res.status)
    if (Array.isArray(detail)) throw new ApiXato("Ma'lumot to'liq emas", res.status)
    if (res.status === 502 || res.status === 504) throw new ApiXato("Server bilan aloqa yo'q. Server ishga tushganini tekshiring.", res.status)
    throw new ApiXato(`Server xatosi (${res.status})`, res.status)
  }
  return (await res.json()) as T
}

const json = (body: unknown): RequestInit => ({
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
})

function query(p: Record<string, string | number | null | undefined>) {
  const q = new URLSearchParams()
  for (const [k, v] of Object.entries(p)) if (v !== undefined && v !== null && v !== '') q.set(k, String(v))
  const s = q.toString()
  return s ? `?${s}` : ''
}

// ------------------------------------------------------------------ tizim

export const health = () => so_rov<Health>('/api/health')

let metaKesh: Promise<Meta> | null = null

/** Ro'yxatlar va nomlar. Server ishlamasa, knowledge/*.yaml dan olingan nusxa. */
export function metaOl(): Promise<Meta> {
  metaKesh ??= so_rov<Meta>('/api/meta').catch(() => {
    metaKesh = null // keyingi safar yana urinib ko'riladi
    return namunaMeta
  })
  return metaKesh
}

/** Benchmark; server ishlamasa namunadagi o'lchov. */
export async function benchmarkOl(): Promise<{ data: Benchmark; namuna: boolean }> {
  try {
    return { data: await so_rov<Benchmark>('/api/benchmark'), namuna: false }
  } catch {
    return { data: namunaBenchmark, namuna: true }
  }
}

// ------------------------------------------------------------------ tahlil

export interface Qoshimcha {
  manba_turi?: string
  kanal?: string
  sana?: string
  havola?: string
}

export async function tahlilMatn(matn: string, q: Qoshimcha): Promise<Hisobot> {
  return tarixgaYoz(await so_rov<Hisobot>('/api/analyze/text', json({ matn, ...bosh(q) })))
}

export async function tahlilRasm(fayl: File, q: Qoshimcha & { izoh_matn?: string }): Promise<Hisobot> {
  const res = await so_rov<Hisobot>(`/api/analyze/image${query({ ...q })}`, {
    method: 'POST',
    headers: { 'Content-Type': fayl.type },
    body: fayl,
  })
  return tarixgaYoz(res)
}

/** Video fon vazifasi sifatida: server bosqichlarni aytib turadi (kadrlar, nutq, reklama qismlari, tahlil). */
export async function tahlilVideo(
  fayl: File,
  q: Qoshimcha & { izoh_matn?: string },
  bosqich?: (matn: string) => void,
): Promise<Hisobot> {
  let job: VideoVazifa
  try {
    job = await so_rov<VideoVazifa>(`/api/analyze/video${query({ ...q, fayl_nomi: fayl.name, fon: 'true' })}`, {
      method: 'POST',
      headers: { 'Content-Type': fayl.type || 'video/mp4' },
      body: fayl,
    })
  } catch (e) {
    if (e instanceof ApiXato && (e.status === 404 || e.status === 405))
      throw new ApiXato("Video tahlili serverda hali yoqilmagan. Hozircha videodan skrinshot olib, Rasm orqali tekshiring.", e.status)
    throw e
  }
  const boshlandi = Date.now()
  while (job.holat !== 'tayyor' && job.holat !== 'xato') {
    bosqich?.(job.bosqich)
    if (Date.now() - boshlandi > 15 * 60 * 1000) throw new ApiXato('Video tahlili juda uzoq davom etdi')
    await new Promise((r) => setTimeout(r, 800))
    job = await so_rov<VideoVazifa>(`/api/vazifa/${encodeURIComponent(job.id)}`)
  }
  if (job.holat === 'xato' || !job.natija) throw new ApiXato(job.xato ?? 'Video tahlil qilinmadi', job.xato_kodi ?? 0)
  return tarixgaYoz(job.natija)
}

export async function tahlilHavola(havola: string): Promise<Hisobot> {
  return tarixgaYoz(await so_rov<Hisobot>('/api/analyze/url', json({ havola })))
}

function bosh(q: Qoshimcha) {
  return Object.fromEntries(Object.entries(q).filter(([, v]) => v !== undefined && v !== ''))
}

// ------------------------------------------------------------------ hisobot

export async function hisobotOl(id: string): Promise<Hisobot> {
  const namuna = namunaHisobot(id) ?? (isNamuna(id) ? await kuzatuvHisoboti(id) : null)
  if (namuna) return namuna
  if (isNamuna(id)) throw new ApiXato('Namuna topilmadi', 404)
  return so_rov<Hisobot>(`/api/reports/${encodeURIComponent(id)}`)
}

export async function qarorYubor(hisobot: Hisobot, topilma: string, qaror: Qaror, izoh?: string): Promise<Hisobot> {
  if (isNamuna(hisobot.id)) {
    // Namuna: server yo'q, qarorni faqat ekranda saqlaymiz.
    const yozuv = { topilma, qaror, izoh: izoh ?? null, vaqt: new Date().toISOString() }
    return { ...hisobot, korib_chiqish: [...hisobot.korib_chiqish, yozuv] }
  }
  // Server javobi: {hisobot: id, korib_chiqish: [...]}
  const javob = await so_rov<{ hisobot: string; korib_chiqish: Hisobot['korib_chiqish'] }>(
    `/api/reports/${encodeURIComponent(hisobot.id)}/review`,
    json({ topilma, qaror, izoh: izoh || null }),
  )
  const yangi = { ...hisobot, korib_chiqish: javob.korib_chiqish }
  tarixgaYoz(yangi)
  return yangi
}

export const isNamuna = (id: string) => id.startsWith(NAMUNA_PREFIX)

export const pdfManzil = (id: string) => `/api/reports/${encodeURIComponent(id)}/pdf`
export const htmlManzil = (id: string) => `/api/reports/${encodeURIComponent(id)}/html`
export const rasmManzil = (id: string) => (isNamuna(id) ? namunaRasm : `/api/reports/${encodeURIComponent(id)}/rasm`)

// ------------------------------------------------------------------ tahlillar tarixi

export interface TarixFiltr {
  daraja?: string
  kirish_turi?: string
  dan?: string
  gacha?: string
  qaror?: string // korilmagan | tasdiqlangan | rad_etilgan
}

const TARIX_KALIT = 'ai17_tarix'

export function qarorHolati(k: Hisobot['korib_chiqish']): QarorHolati {
  if (!k.length) return 'korilmagan'
  // Har bir topilma bo'yicha oxirgi qaror.
  const oxirgi = new Map(k.map((x) => [x.topilma, x.qaror]))
  return [...oxirgi.values()].some((q) => q === 'tasdiqlash') ? 'tasdiqlangan' : 'rad_etilgan'
}

function qatorga(h: Hisobot): TarixQator {
  return {
    id: h.id,
    yaratilgan: h.yaratilgan,
    kirish_turi: h.kirish_turi,
    daraja: h.daraja,
    kategoriya: h.kategoriya,
    matn: h.matn.slice(0, 160),
    topilmalar: h.topilmalar.length,
    holat: qarorHolati(h.korib_chiqish),
    kanal: h.kanal,
  }
}

function lokalTarix(): TarixQator[] {
  try {
    return JSON.parse(localStorage.getItem(TARIX_KALIT) ?? '[]') as TarixQator[]
  } catch {
    return []
  }
}

/** Shu brauzerda qilingan tekshiruvlar: server ro'yxati ishlamasa zaxira. */
function tarixgaYoz(h: Hisobot): Hisobot {
  try {
    const q = qatorga(h)
    const royxat = [q, ...lokalTarix().filter((x) => x.id !== h.id)].slice(0, 300)
    localStorage.setItem(TARIX_KALIT, JSON.stringify(royxat))
  } catch {
    /* localStorage yopiq */
  }
  return h
}

/** Server qatorini bir xil shaklga keltirish (maydon nomlari biroz farq qilishi mumkin). */
function normQator(r: Record<string, unknown>): TarixQator {
  const k = (r.korib_chiqish as Hisobot['korib_chiqish'] | undefined) ?? null
  const holatXom = String(r.holat ?? r.qaror_holati ?? r.qaror ?? '')
  const holat: QarorHolati = /tasdiq/.test(holatXom)
    ? 'tasdiqlangan'
    : /rad/.test(holatXom)
      ? 'rad_etilgan'
      : k
        ? qarorHolati(k)
        : 'korilmagan'
  const t = r.topilmalar ?? r.topilmalar_soni
  return {
    id: String(r.id),
    yaratilgan: String(r.yaratilgan ?? ''),
    kirish_turi: String(r.kirish_turi ?? ''),
    daraja: (r.daraja as Daraja) ?? 'YASHIL',
    kategoriya: String(r.kategoriya ?? ''),
    matn: String(r.matn_boshi ?? r.matn ?? ''),
    topilmalar: Array.isArray(t) ? t.length : Number(t ?? 0),
    holat,
    kanal: (r.kanal as string | null) ?? null,
  }
}

function lokalFiltr(q: TarixQator[], f: TarixFiltr) {
  return q.filter(
    (x) =>
      (!f.daraja || x.daraja === f.daraja) &&
      (!f.kirish_turi || x.kirish_turi === f.kirish_turi) &&
      (!f.qaror || x.holat === f.qaror) &&
      (!f.dan || x.yaratilgan.slice(0, 10) >= f.dan) &&
      (!f.gacha || x.yaratilgan.slice(0, 10) <= f.gacha),
  )
}

export async function tarixOl(
  f: TarixFiltr,
  limit: number,
  offset: number,
): Promise<{ qatorlar: TarixQator[]; jami: number | null; manba: 'server' | 'brauzer' }> {
  try {
    const javob = await so_rov<unknown>(`/api/reports${query({ ...f, limit, offset })}`)
    const obj = (Array.isArray(javob) ? { r: javob } : javob) as Record<string, unknown>
    const royxat = (Array.isArray(javob)
      ? javob
      : (obj.tahlillar ?? obj.hisobotlar ?? obj.natija ?? obj.qatorlar ?? obj.items ?? [])) as Record<string, unknown>[]
    const jami = typeof obj.jami === 'number' ? obj.jami : typeof obj.total === 'number' ? obj.total : null
    return { qatorlar: royxat.map(normQator), jami, manba: 'server' }
  } catch (e) {
    // Endpoint hali yo'q yoki server o'chiq: shu brauzerdagi tekshiruvlar.
    if (e instanceof ApiXato && e.status && e.status !== 404 && e.status !== 405 && e.status !== 502) throw e
    const hammasi = lokalFiltr(lokalTarix(), f)
    return { qatorlar: hammasi.slice(offset, offset + limit), jami: hammasi.length, manba: 'brauzer' }
  }
}

// ------------------------------------------------------------------ kanal skaneri

export const kanalSkanerBoshla = (kanal: string, limit: number, manba: string) =>
  so_rov<KanalSkaner>('/api/channels/scan', json({ kanal, limit, manba }))

export const kanalSkanerHolati = (id: string) => so_rov<KanalSkaner>(`/api/channels/${encodeURIComponent(id)}`)
