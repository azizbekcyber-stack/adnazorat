// Qonun sahifasi: "Reklama to'g'risida"gi Qonunning to'liq matni. Mundarija, qidiruv, moddaga havola,
// iqtibos qilingan xatboshilarni ajratish (?p=2,13), tizim qoidalari bilan bog'lanish.
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { DarajaBelgi } from '../components/DarajaBelgi'
import { Card, INPUT, Yuklanmoqda } from '../components/ui'
import { metaOl } from '../lib/api'
import type { Meta } from '../lib/mock'
import { bandmi, boblarga, lexHavola, norm, QONUN, qonunYukla, type Alifbo, type Modda } from '../lib/qonun'
import type { Daraja } from '../lib/types'

const SOZ = { latn: { modda: 'modda', bob: 'bob' }, cyrl: { modda: 'модда', bob: 'боб' } }

export function Qonun() {
  const { modda: moddaParam } = useParams()
  const [params, setParams] = useSearchParams()
  const navigate = useNavigate()
  const alifbo: Alifbo = params.get('a') === 'cyrl' ? 'cyrl' : 'latn'
  const q = params.get('q') ?? ''
  const s = SOZ[alifbo]
  const ajratilgan = (params.get('p') ?? '').split(',').filter(Boolean).map(Number)
  const [moddalar, setModdalar] = useState<Modda[] | null>(null)
  const [meta, setMeta] = useState<Meta | null>(null)
  const [mundarija, setMundarija] = useState(false) // telefonda
  const royxat = useRef<HTMLDivElement>(null)

  useEffect(() => {
    let bekor = false
    qonunYukla(alifbo).then((m) => !bekor && setModdalar(m))
    return () => {
      bekor = true
    }
  }, [alifbo])

  useEffect(() => {
    metaOl().then(setMeta)
  }, [])

  const boblar = useMemo(() => (moddalar ? boblarga(moddalar) : []), [moddalar])
  const raqam = moddaParam ? Number(moddaParam) : null
  const modda = moddalar?.find((m) => m.article === raqam) ?? null

  // Mundarijada tanlangan modda ko'rinib tursin (faqat ro'yxat ichida aylantiriladi, sahifa emas).
  useEffect(() => {
    const c = royxat.current
    const el = c?.querySelector<HTMLElement>('[data-faol]')
    if (c && el && (el.offsetTop < c.scrollTop || el.offsetTop > c.scrollTop + c.clientHeight - 40))
      c.scrollTop = el.offsetTop - c.clientHeight / 3
  }, [raqam, moddalar])

  // Modda -> unga tayanadigan tizim qoidalari
  const qoidalar = useMemo(() => {
    const r = new Map<number, Meta['qoidalar']>()
    for (const x of meta?.qoidalar ?? []) for (const m of x.moddalar) r.set(m, [...(r.get(m) ?? []), x])
    return r
  }, [meta])

  function param(o: Record<string, string | null>) {
    const p = new URLSearchParams(params)
    for (const [k, v] of Object.entries(o)) {
      if (v) p.set(k, v)
      else p.delete(k)
    }
    return p.toString() ? `?${p}` : ''
  }
  const moddaga = (n: number, qoldir: { q?: boolean } = {}) =>
    `/qonun/${n}${param({ p: null, q: qoldir.q ? q : null })}`

  return (
    <div className="space-y-5">
      {/* Sarlavha */}
      <Card className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <Link to={`/qonun${param({ p: null, q: null })}`} className="text-2xl font-bold tracking-tight hover:text-brand">
            {QONUN.nomi}
          </Link>
          <p className="mt-1 text-sm text-slate-600">
            {QONUN.raqam} · {QONUN.sana} · {moddalar?.length ?? 53} modda, {boblar.length || 7} bob · lex.uz rasmiy matni
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex rounded-lg border border-slate-300 p-0.5 text-sm" role="group" aria-label="Alifbo">
            {(['latn', 'cyrl'] as const).map((a) => (
              <button
                key={a}
                type="button"
                onClick={() => setParams(new URLSearchParams(param({ a: a === 'cyrl' ? 'cyrl' : null }).slice(1)))}
                className={`rounded-md px-3 py-1 font-medium ${alifbo === a ? 'bg-slate-900 text-white' : 'text-slate-600 hover:bg-slate-100'}`}
              >
                {a === 'latn' ? 'Lotin' : 'Кирилл'}
              </button>
            ))}
          </div>
          <a
            href={modda ? lexHavola(modda) : QONUN.lex}
            target="_blank"
            rel="noreferrer noopener"
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium hover:bg-slate-50"
          >
            lex.uz ↗
          </a>
        </div>
      </Card>

      {!moddalar ? (
        <Yuklanmoqda matn="Qonun matni yuklanmoqda…" />
      ) : (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-[320px_minmax(0,1fr)]">
          {/* Mundarija va qidiruv */}
          <aside className="lg:sticky lg:top-20 lg:self-start">
            <button
              type="button"
              onClick={() => setMundarija(!mundarija)}
              className="mb-3 flex w-full items-center justify-between rounded-xl border border-slate-200 bg-white px-4 py-3 text-sm font-semibold lg:hidden"
            >
              Mundarija va qidiruv <span className="text-slate-400">{mundarija ? '▴' : '▾'}</span>
            </button>
            <div className={`${mundarija ? 'block' : 'hidden'} rounded-2xl border border-slate-200 bg-white shadow-sm lg:block`}>
              <div className="border-b border-slate-100 p-3">
                <input
                  type="search"
                  value={q}
                  onChange={(e) => setParams(new URLSearchParams(param({ q: e.target.value || null }).slice(1)), { replace: true })}
                  placeholder={alifbo === 'cyrl' ? 'Қидириш: валюта, алкоголь…' : "Qidirish: valyuta, alkogol, jarima…"}
                  className={INPUT}
                />
              </div>
              <div ref={royxat} className="relative max-h-[calc(100vh-14rem)] overflow-y-auto p-2">
                {q.trim().length >= 2 ? (
                  <Qidiruv moddalar={moddalar} q={q} havola={(n) => moddaga(n, { q: true })} tanla={() => setMundarija(false)} />
                ) : (
                  <nav aria-label="Mundarija">
                    {boblar.map((b) => (
                      <div key={b.no} className="mb-2">
                        <div className="px-2 pt-2 pb-1 text-xs font-semibold tracking-wide text-slate-500 uppercase">
                          {b.no}-{s.bob} · {b.title}
                        </div>
                        <ul>
                          {b.moddalar.map((m) => (
                            <li key={m.article}>
                              <Link
                                to={moddaga(m.article)}
                                data-faol={m.article === raqam || undefined}
                                aria-current={m.article === raqam ? 'page' : undefined}
                                onClick={() => setMundarija(false)}
                                className={`flex gap-2 rounded-lg px-2 py-1.5 text-sm ${
                                  m.article === raqam ? 'bg-brand-bg font-semibold text-brand' : 'text-slate-700 hover:bg-slate-50'
                                }`}
                              >
                                <span className="w-7 shrink-0 text-right font-mono text-xs leading-5 text-slate-400">{m.article}</span>
                                <span className="min-w-0 flex-1">{m.title}</span>
                                {qoidalar.has(m.article) && (
                                  <span
                                    title={`${qoidalar.get(m.article)!.length} ta tizim qoidasi`}
                                    className="mt-1.5 size-1.5 shrink-0 rounded-full bg-brand"
                                  />
                                )}
                              </Link>
                            </li>
                          ))}
                        </ul>
                      </div>
                    ))}
                  </nav>
                )}
              </div>
            </div>
          </aside>

          {/* Asosiy qism */}
          <div className="min-w-0">
            {raqam !== null && !modda ? (
              <Card>
                <p className="text-slate-600">{raqam}-modda topilmadi. Qonunda 1–{moddalar.length} moddalar bor.</p>
              </Card>
            ) : modda ? (
              <ModdaKorinish
                key={`${modda.article}-${alifbo}`}
                modda={modda}
                moddalar={moddalar}
                ajratilgan={ajratilgan}
                q={q}
                qoidalar={qoidalar.get(modda.article) ?? []}
                s={s}
                moddaga={moddaga}
              />
            ) : (
              <Umumiy boblar={boblar} qoidalar={qoidalar} moddaga={moddaga} navigate={navigate} />
            )}
          </div>
        </div>
      )}
    </div>
  )
}

// ------------------------------------------------------------------ bosh ko'rinish

function Umumiy({
  boblar,
  qoidalar,
  moddaga,
  navigate,
}: {
  boblar: ReturnType<typeof boblarga>
  qoidalar: Map<number, Meta['qoidalar']>
  moddaga: (n: number) => string
  navigate: (to: string) => void
}) {
  const hammasi = boblar.flatMap((b) => b.moddalar)
  // Tizim qoidalari eng ko'p tayanadigan moddalar: inspektorga eng kerakli.
  const kerakli = [...qoidalar.entries()]
    .sort((a, b) => b[1].length - a[1].length)
    .slice(0, 6)
    .map(([n, r]) => ({ m: hammasi.find((x) => x.article === n), r }))
    .filter((x) => x.m)

  return (
    <div className="space-y-5">
      {kerakli.length > 0 && (
        <section>
          <h2 className="mb-3 text-sm font-semibold text-slate-600">Tekshiruvda eng ko'p kerak bo'ladigan moddalar</h2>
          <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {kerakli.map(({ m, r }) => (
              <li key={m!.article}>
                <Link
                  to={moddaga(m!.article)}
                  className="flex h-full flex-col gap-1 rounded-xl border border-slate-200 bg-white p-4 transition hover:border-slate-300 hover:shadow-sm"
                >
                  <span className="font-mono text-xs text-slate-500">{m!.article}-modda</span>
                  <span className="font-semibold text-slate-900">{m!.title}</span>
                  <span className="mt-auto pt-1 text-xs text-brand">{r.length} ta tizim qoidasi</span>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section>
        <h2 className="mb-3 text-sm font-semibold text-slate-600">Boblar</h2>
        <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {boblar.map((b) => (
            <li key={b.no}>
              <button
                type="button"
                onClick={() => navigate(moddaga(b.moddalar[0].article))}
                className="flex h-full w-full flex-col gap-1 rounded-xl border border-slate-200 bg-white p-4 text-left transition hover:border-slate-300 hover:shadow-sm"
              >
                <span className="text-xs font-semibold tracking-wide text-slate-500 uppercase">{b.no}-bob</span>
                <span className="font-semibold text-slate-900">{b.title}</span>
                <span className="text-xs text-slate-500">
                  {b.moddalar[0].article}–{b.moddalar[b.moddalar.length - 1].article}-moddalar · {b.moddalar.length} ta
                </span>
              </button>
            </li>
          ))}
        </ul>
      </section>
    </div>
  )
}

// ------------------------------------------------------------------ modda

function ModdaKorinish({
  modda: m,
  moddalar,
  ajratilgan,
  q,
  qoidalar,
  moddaga,
  s,
}: {
  s: (typeof SOZ)[Alifbo]
  modda: Modda
  moddalar: Modda[]
  ajratilgan: number[]
  q: string
  qoidalar: Meta['qoidalar']
  moddaga: (n: number, o?: { q?: boolean }) => string
}) {
  const [nusxa, setNusxa] = useState(false)
  const birinchi = useRef<HTMLParagraphElement>(null)
  const oldingi = moddalar.find((x) => x.article === m.article - 1)
  const keyingi = moddalar.find((x) => x.article === m.article + 1)

  useEffect(() => {
    if (birinchi.current) birinchi.current.scrollIntoView({ behavior: 'smooth', block: 'center' })
    else window.scrollTo({ top: 0 })
  }, [])

  async function nusxaOl() {
    const matn = `${m.article}-${s.modda}. ${m.title}\n\n${m.paragraphs.join('\n')}\n\n${QONUN.nomi}, ${QONUN.raqam}`
    try {
      await navigator.clipboard.writeText(matn)
      setNusxa(true)
      setTimeout(() => setNusxa(false), 2000)
    } catch {
      /* ruxsat yo'q */
    }
  }

  const birinchiIndeks = ajratilgan.length ? Math.min(...ajratilgan) : -1
  return (
    <article className="space-y-5">
      <Card>
        {m.chapter && (
          <div className="mb-1 text-xs font-semibold tracking-wide text-slate-500 uppercase">
            {m.chapter.no}-{s.bob} · {m.chapter.title}
          </div>
        )}
        <div className="flex flex-wrap items-start justify-between gap-3">
          <h1 className="text-xl font-bold sm:text-2xl">
            {m.article}-{s.modda}. {m.title}
          </h1>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={nusxaOl}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium hover:bg-slate-50"
            >
              {nusxa ? 'Nusxa olindi ✓' : 'Nusxa olish'}
            </button>
            <a
              href={lexHavola(m)}
              target="_blank"
              rel="noreferrer noopener"
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium hover:bg-slate-50"
            >
              lex.uz ↗
            </a>
          </div>
        </div>

        {ajratilgan.length > 0 && (
          <p className="mt-3 rounded-lg bg-sariq-bg px-3 py-2 text-sm text-slate-700">
            Tahlilda iqtibos qilingan xatboshilar sariq rangda ajratilgan.
          </p>
        )}

        <div className="mt-5 space-y-3 font-serif text-[17px] leading-relaxed text-slate-800">
          {m.paragraphs.map((p, i) => {
            const ajr = ajratilgan.includes(i)
            return (
              <p
                key={i}
                ref={i === birinchiIndeks ? birinchi : undefined}
                className={`${bandmi(m.paragraphs, i) ? 'pl-6' : ''} ${
                  ajr ? '-mx-3 rounded-lg border-l-4 border-sariq bg-sariq-bg px-3 py-1' : ''
                }`}
              >
                <Belgila matn={p} q={q} />
              </p>
            )
          })}
        </div>

        {m.changes.length > 0 && (
          <details className="mt-6 rounded-lg bg-slate-50 px-4 py-2 text-sm">
            <summary className="cursor-pointer font-medium text-slate-600">Tahrir tarixi · {m.changes.length}</summary>
            <ul className="mt-2 space-y-1 text-slate-600">
              {m.changes.map((c, i) => (
                <li key={i}>{c}</li>
              ))}
            </ul>
          </details>
        )}
      </Card>

      {qoidalar.length > 0 && (
        <Card>
          <h2 className="mb-1 font-semibold">Bu modda bo'yicha tizim tekshiradigan qoidalar</h2>
          <p className="mb-3 text-sm text-slate-500">Reklama tekshirilganda shu qoidalar ishlaydi va shu moddaga iqtibos beradi.</p>
          <ul className="divide-y divide-slate-100">
            {qoidalar.map((r) => (
              <li key={r.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2.5">
                <span className="min-w-0 flex-1 text-sm text-slate-800">{r.nomi}</span>
                <span className="font-mono text-xs text-slate-400">{r.id}</span>
                {(r.daraja === 'QIZIL' || r.daraja === 'SARIQ' || r.daraja === 'YASHIL') && (
                  <DarajaBelgi daraja={r.daraja as Daraja} />
                )}
              </li>
            ))}
          </ul>
        </Card>
      )}

      <nav className="grid grid-cols-2 gap-3" aria-label="Moddalar">
        {oldingi ? (
          <Link to={moddaga(oldingi.article, { q: true })} className="rounded-xl border border-slate-200 bg-white p-3 hover:border-slate-300">
            <span className="block text-xs text-slate-500">← {oldingi.article}-modda</span>
            <span className="line-clamp-1 text-sm font-medium">{oldingi.title}</span>
          </Link>
        ) : (
          <span />
        )}
        {keyingi && (
          <Link
            to={moddaga(keyingi.article, { q: true })}
            className="rounded-xl border border-slate-200 bg-white p-3 text-right hover:border-slate-300"
          >
            <span className="block text-xs text-slate-500">{keyingi.article}-modda →</span>
            <span className="line-clamp-1 text-sm font-medium">{keyingi.title}</span>
          </Link>
        )}
      </nav>
    </article>
  )
}

// ------------------------------------------------------------------ qidiruv

function Qidiruv({
  moddalar,
  q,
  havola,
  tanla,
}: {
  moddalar: Modda[]
  q: string
  havola: (n: number) => string
  tanla: () => void
}) {
  const nq = norm(q.trim())
  const natija = moddalar
    .map((m) => {
      const sarlavhada = norm(m.title).includes(nq) || String(m.article) === nq
      const xatbosh = m.paragraphs.find((p) => norm(p).includes(nq))
      const soni = m.paragraphs.reduce((s, p) => s + norm(p).split(nq).length - 1, 0)
      return { m, sarlavhada, xatbosh, soni }
    })
    .filter((x) => x.sarlavhada || x.soni > 0)
    .sort((a, b) => Number(b.sarlavhada) - Number(a.sarlavhada) || b.soni - a.soni)

  if (natija.length === 0) return <p className="px-2 py-6 text-center text-sm text-slate-500">«{q}» topilmadi.</p>
  return (
    <div>
      <div className="px-2 pb-2 text-xs text-slate-500">{natija.length} ta moddada topildi</div>
      <ul className="space-y-1">
        {natija.map(({ m, xatbosh, soni }) => (
          <li key={m.article}>
            <Link to={havola(m.article)} onClick={tanla} className="block rounded-lg px-2 py-2 hover:bg-slate-50">
              <span className="flex items-baseline gap-2 text-sm font-medium text-slate-800">
                <span className="font-mono text-xs text-slate-400">{m.article}</span>
                <span className="min-w-0 flex-1">
                  <Belgila matn={m.title} q={q} />
                </span>
                {soni > 0 && <span className="text-xs text-slate-400">{soni}×</span>}
              </span>
              {xatbosh && (
                <span className="mt-0.5 line-clamp-2 block pl-7 text-xs text-slate-500">
                  <Belgila matn={parcha(xatbosh, nq)} q={q} />
                </span>
              )}
            </Link>
          </li>
        ))}
      </ul>
    </div>
  )
}

/** Uzun xatboshidan topilgan so'z atrofidagi parcha. */
function parcha(p: string, nq: string) {
  const i = norm(p).indexOf(nq)
  if (i < 60) return p
  return '…' + p.slice(i - 50)
}

/** Matnda qidiruv so'zini belgilash (apostrof turlaridan qat'i nazar). */
function Belgila({ matn, q }: { matn: string; q: string }): ReactNode {
  const nq = norm(q.trim())
  if (nq.length < 2) return matn
  const nm = norm(matn) // uzunligi matn bilan bir xil: faqat harf almashtirildi
  const qismlar: ReactNode[] = []
  let pos = 0
  for (let i = nm.indexOf(nq); i !== -1; i = nm.indexOf(nq, i + nq.length)) {
    qismlar.push(matn.slice(pos, i), <mark key={i} className="rounded bg-sariq-mark px-0.5 text-inherit">{matn.slice(i, i + nq.length)}</mark>)
    pos = i + nq.length
  }
  qismlar.push(matn.slice(pos))
  return <>{qismlar}</>
}
