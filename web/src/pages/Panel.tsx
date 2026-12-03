// Nazorat paneli (bosh sahifa): qo'mita inspektori uchun bir qarashda holat.
// Faqat mavjud API: /api/monitoring/status, /api/monitoring/alerts (+ /alerts/{id} navbatdagi 10 ta yozuv uchun),
// /api/monitoring/sources. Server bo'lmasa namuna raqamlari ko'rsatilmaydi: hamma raqam serverdan.
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import { DarajaIkonka } from '../components/DarajaBelgi'
import { PlatformaIkonka } from '../components/Platforma'
import { TekshirishTugmasi } from '../components/TekshirishTugmasi'
import { TurBelgisi } from '../components/PostTuri'
import { BoshHolat, Card, Sarlavha, XatoBlok, Yuklanmoqda } from '../components/ui'
import { DARAJA_KLASS } from '../lib/daraja'
import { davomiylik, nisbiyVaqt, son } from '../lib/format'
import {
  bildirishnomaOl,
  bildirishnomalarOl,
  filtrla,
  kuzatuvHolatiOl,
  manbalarOl,
  PLATFORMA,
  saralash,
  tartibla,
  yangilanishniKuzat,
  type BildirishnomaQator,
  type KuzatuvHolati,
  type KuzatuvManbasi,
} from '../lib/kuzatuv'
import type { Daraja } from '../lib/types'

const YANGILASH_MS = 30_000
const NAVBAT_SONI = 10
const KUN_7 = 7 * 86_400_000

interface Malumot {
  qatorlar: BildirishnomaQator[]
  manbalar: KuzatuvManbasi[]
  holat: KuzatuvHolati | null
  vaqt: number
}

/** Navbatdagi yozuvning tafsilotidan olinadigan qism: asosiy modda va video vaqt oralig'i. */
interface Tafsilot {
  modda: number | null
  moddaNomi: string | null
  oraliq: [number, number] | null
}

export function Panel() {
  const [m, setM] = useState<Malumot | null>(null)
  const [oflayn, setOflayn] = useState(false)
  const [xato, setXato] = useState<string | null>(null)

  useEffect(() => {
    let bekor = false
    const yukla = async () => {
      try {
        const [b, s, h] = await Promise.all([bildirishnomalarOl(), manbalarOl(), kuzatuvHolatiOl()])
        if (bekor) return
        // namuna = server javob bermadi: soxta raqam ko'rsatmaymiz
        if (b.namuna || s.namuna || h === null) {
          setOflayn(true)
          return
        }
        setOflayn(false)
        setXato(null)
        setM({ qatorlar: b.bildirishnomalar, manbalar: s.data, holat: h, vaqt: Date.now() })
      } catch (e) {
        if (!bekor) setXato(e instanceof Error ? e.message : String(e))
      }
    }
    yukla()
    const t = setInterval(yukla, YANGILASH_MS)
    const off = yangilanishniKuzat(yukla)
    return () => {
      bekor = true
      clearInterval(t)
      off()
    }
  }, [])

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Nazorat paneli</h1>
          {m?.holat && <KuzatuvQatori holat={m.holat} />}
        </div>
        <div className="flex flex-col items-end gap-1">
          {!oflayn && <TekshirishTugmasi />}
          {m && <span className="text-xs text-slate-400">Yangilandi: {new Date(m.vaqt).toLocaleTimeString('uz')} · har 30 soniyada</span>}
        </div>
      </div>

      {xato && <XatoBlok>{xato}</XatoBlok>}
      {oflayn ? (
        <BoshHolat title="Server bilan aloqa yo'q">
          Panel faqat serverdagi haqiqiy ma'lumotni ko'rsatadi. Server ishga tushgach, sahifa o'zi yangilanadi.
        </BoshHolat>
      ) : m === null ? (
        !xato && <Yuklanmoqda />
      ) : (
        <>
          <Kartalar m={m} />
          <div className="grid gap-6 lg:grid-cols-3">
            <div className="min-w-0 lg:col-span-2">
              <Navbat qatorlar={m.qatorlar} ishlayapti={!!m.holat?.ishlayapti} />
            </div>
            <div className="min-w-0 space-y-6">
              <Moddalar qatorlar={m.qatorlar} hozir={m.vaqt} />
              <ManbalarHolati manbalar={m.manbalar} />
            </div>
          </div>
        </>
      )}

      <div className="flex justify-center border-t border-slate-200 pt-6">
        <Link
          to="/tekshirish"
          className="inline-flex items-center gap-2 rounded-lg bg-brand px-5 py-3 text-sm font-semibold text-white hover:bg-brand-hover"
        >
          Tezkor tekshiruv: reklama matni, rasm yoki video →
        </Link>
      </div>
    </div>
  )
}

function KuzatuvQatori({ holat }: { holat: KuzatuvHolati }) {
  return (
    <p className="mt-1 flex flex-wrap items-center gap-x-2 text-sm text-slate-600">
      <span className={`inline-flex items-center gap-1.5 font-medium ${holat.ishlayapti ? 'text-yashil' : 'text-slate-500'}`}>
        <span className={`size-2 rounded-full ${holat.ishlayapti ? 'bg-yashil' : 'bg-slate-400'}`} />
        {holat.ishlayapti ? 'Kuzatuv ishlamoqda' : "Kuzatuv to'xtatilgan"}
      </span>
      {holat.oxirgi_tekshiruv && <span>· oxirgi tekshiruv {nisbiyVaqt(holat.oxirgi_tekshiruv)}</span>}
      {holat.ishlayapti && holat.keyingi && (
        <span>· keyingisi {new Date(holat.keyingi).toLocaleTimeString('uz', { hour: '2-digit', minute: '2-digit' })} da</span>
      )}
    </p>
  )
}

// ------------------------------------------------------------------ 4 ta karta

function Kartalar({ m }: { m: Malumot }) {
  const faol = filtrla(m.qatorlar, { holat: 'faol' })
  const qizil = faol.filter((q) => q.daraja === 'QIZIL').length
  const sariq = faol.filter((q) => q.daraja === 'SARIQ').length
  const n = m.holat?.oxirgi_natija
  const tahlil30 = m.manbalar.reduce((s, x) => s + x.tekshirilgan, 0)
  const faolManba = m.manbalar.filter((x) => x.faol)
  const tg = faolManba.filter((x) => x.platforma === 'telegram').length
  const ig = faolManba.filter((x) => x.platforma === 'instagram').length

  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      <KartaHavola
        to="/kuzatuv?daraja=QIZIL"
        label="Ko'rib chiqilmagan QIZIL"
        qiymat={qizil}
        urg={qizil > 0 ? 'border-qizil/50 bg-qizil-bg' : undefined}
        rang={qizil > 0 ? 'text-qizil' : undefined}
        izoh="Aniq qoidabuzarlik ehtimoli"
      />
      <KartaHavola
        to="/kuzatuv?daraja=SARIQ"
        label="Ko'rib chiqilmagan SARIQ"
        qiymat={sariq}
        urg={sariq > 0 ? 'border-sariq/50 bg-sariq-bg' : undefined}
        rang={sariq > 0 ? 'text-sariq' : undefined}
        izoh="Inspektor tekshiruvi kerak"
      />
      <KartaHavola
        to="/kuzatuv?holat=hammasi&tartib=yangi"
        label="Oxirgi tekshiruvda"
        qiymat={n ? son(n.yangi_postlar) : '—'}
        izoh={
          n ? (
            <>
              yangi post, {son(n.saralashdan_otdi)} tasi saralashdan o'tdi · 30 kunda {son(tahlil30)} ta tahlil
            </>
          ) : (
            `Hali tekshiruv bo'lmadi · 30 kunda ${son(tahlil30)} ta tahlil`
          )
        }
      />
      <KartaHavola
        to="/manbalar"
        label="Faol manbalar"
        qiymat={faolManba.length}
        izoh={`Telegram ${tg} · Instagram ${ig}`}
      />
    </div>
  )
}

function KartaHavola({
  to,
  label,
  qiymat,
  izoh,
  urg,
  rang,
}: {
  to: string
  label: string
  qiymat: ReactNode
  izoh: ReactNode
  urg?: string
  rang?: string
}) {
  return (
    <Link
      to={to}
      className={`block rounded-xl border px-4 py-3 shadow-sm transition hover:-translate-y-0.5 hover:shadow-md ${urg ?? 'border-slate-200 bg-white'}`}
    >
      <div className="text-xs font-medium text-slate-500">{label}</div>
      <div className={`mt-0.5 text-3xl font-bold tabular-nums ${rang ?? 'text-slate-900'}`}>{qiymat}</div>
      <div className="text-xs text-slate-500">{izoh}</div>
    </Link>
  )
}

// ------------------------------------------------------------------ navbat (chap, 2/3)

function Navbat({ qatorlar, ishlayapti }: { qatorlar: BildirishnomaQator[]; ishlayapti: boolean }) {
  const royxat = saralash(filtrla(qatorlar, { holat: 'faol' }), 'ogir').slice(0, NAVBAT_SONI)
  const tafsilot = useTafsilotlar(royxat)
  const jami = filtrla(qatorlar, { holat: 'faol' }).length

  return (
    <Card className="p-0! sm:p-0!">
      <div className="flex items-center justify-between gap-3 border-b border-slate-100 px-5 py-4">
        <Sarlavha>Navbat: ko'rib chiqilmagan, QIZIL birinchi</Sarlavha>
        {jami > 0 && (
          <Link to="/kuzatuv" className="shrink-0 text-sm font-semibold whitespace-nowrap text-brand hover:underline">
            Hammasi ({jami}) →
          </Link>
        )}
      </div>
      {royxat.length === 0 ? (
        <div className="p-5">
          <BoshHolat title={ishlayapti ? "Hozircha bildirishnoma yo'q, kuzatuv ishlamoqda" : "Ko'rib chiqilmagan bildirishnoma yo'q"}>
            Yangi qoidabuzarlik topilsa, shu yerda paydo bo'ladi.
          </BoshHolat>
        </div>
      ) : (
        <ul className="divide-y divide-slate-100">
          {royxat.map((q) => (
            <NavbatQatori key={q.id} q={q} t={tafsilot[q.id]} />
          ))}
        </ul>
      )}
    </Card>
  )
}

/** Navbatdagi yozuvlarning tafsiloti (asosiy modda, video oralig'i): har id bir marta so'raladi. */
function useTafsilotlar(royxat: BildirishnomaQator[]): Record<string, Tafsilot> {
  const [t, setT] = useState<Record<string, Tafsilot>>({})
  const soralgan = useRef(new Set<string>())
  const kalit = royxat.map((q) => q.id).join(',')
  useEffect(() => {
    for (const id of kalit.split(',').filter(Boolean)) {
      if (soralgan.current.has(id)) continue
      soralgan.current.add(id)
      bildirishnomaOl(id)
        .then(({ data, namuna }) => {
          if (!data || namuna) return
          const h = data.hisobot
          const top = tartibla(h)[0]
          const qism = top?.qism != null ? h.video?.reklama_qismlari?.find((x) => x.indeks === top.qism) : undefined
          const iq = top?.iqtiboslar.find((x) => x.modda === top.moddalar[0])
          setT((o) => ({
            ...o,
            [id]: {
              modda: top?.moddalar[0] ?? null,
              moddaNomi: iq?.modda_nomi ?? null,
              oraliq: qism ? [qism.boshlanish_s, qism.tugash_s] : null,
            },
          }))
        })
        .catch(() => soralgan.current.delete(id)) // keyingi yangilanishda yana urinadi
    }
  }, [kalit])
  return t
}

/** "DeepSeek: deepseek-flash" -> "DeepSeek", "Lokal: qwen3" -> "Lokal", "Qoidalar (zaxira)" o'zgarmaydi. */
const provayder = (r?: string) => (r ? r.split(':')[0] : null)

function NavbatQatori({ q, t }: { q: BildirishnomaQator; t?: Tafsilot }) {
  const k = DARAJA_KLASS[q.daraja]
  const iqtibos = q.parchalar[0] ?? q.matn_boshi.slice(0, 120)
  const m = q.material
  const oraliq = t?.oraliq ?? (m.boshlanish_s !== undefined && m.davomiylik_s !== undefined ? [m.boshlanish_s, m.davomiylik_s] : null)
  const modda = t ? t.modda : null
  const p = provayder(q.tahlil_rejimi)
  return (
    <li className={`flex items-start gap-3 px-4 py-3.5 sm:px-5 ${q.oqilgan ? '' : 'bg-brand-bg/30'}`}>
      <span className={`mt-0.5 flex shrink-0 items-center gap-1 text-xs font-bold sm:w-16 ${k.matn}`}>
        <span className="sr-only sm:not-sr-only">{q.daraja}</span>
        <DarajaIkonka daraja={q.daraja as Daraja} className="size-4 sm:order-first" />
      </span>
      <div className="min-w-0 flex-1 space-y-1">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
          <PlatformaIkonka platforma={q.manba.platforma} className="size-4 text-slate-500" />
          <span className="font-semibold text-slate-900">{q.manba.nomi}</span>
          <span className="text-xs text-slate-400">{PLATFORMA[q.manba.platforma]}</span>
          {q.demo && <span className="rounded bg-violet-700 px-1.5 py-0.5 text-[10px] font-bold tracking-wide text-white">DEMO</span>}
          <TurBelgisi tasnif={q.tasnif} />
          <span className="ml-auto text-xs text-slate-500">{nisbiyVaqt(q.yaratilgan)}</span>
        </div>
        <div className="text-sm text-slate-800">{q.sarlavha}</div>
        {iqtibos && (
          <div className="line-clamp-1 text-sm text-slate-600">
            <mark className={`rounded px-1 text-slate-900 ${k.mark}`}>«{iqtibos}»</mark>
          </div>
        )}
        <div className="flex flex-wrap items-center gap-x-2 text-xs text-slate-500">
          {modda !== null ? (
            <Link to={`/qonun/${modda}`} className="font-medium text-slate-700 hover:text-brand hover:underline" title={t?.moddaNomi ?? undefined}>
              {modda}-modda{t?.moddaNomi ? `: ${t.moddaNomi}` : ''}
            </Link>
          ) : (
            q.moddalar.length > 0 && <span>{q.moddalar.map((x) => `${x}-m.`).join(', ')}</span>
          )}
          {oraliq && (
            <span>
              · video {davomiylik(oraliq[0])}–{davomiylik(oraliq[1])}
            </span>
          )}
          {p && <span>· {p}</span>}
        </div>
        <Link to={`/kuzatuv/${q.id}`} className="inline-block pt-1 text-sm font-semibold text-brand hover:underline sm:hidden">
          Ochish →
        </Link>
      </div>
      <Link
        to={`/kuzatuv/${q.id}`}
        className="hidden shrink-0 self-center rounded-lg sm:block border border-slate-300 bg-white px-3 py-1.5 text-sm font-semibold text-slate-800 hover:bg-slate-50"
      >
        Ochish
      </Link>
    </li>
  )
}

// ------------------------------------------------------------------ o'ng ustun (1/3)

/** hozir: ma'lumot yuklangan vaqt (render ichida Date.now() emas). */
function Moddalar({ qatorlar, hozir }: { qatorlar: BildirishnomaQator[]; hozir: number }) {
  const chegara = hozir - KUN_7
  const soni = new Map<number, number>()
  for (const q of qatorlar) {
    if (new Date(q.yaratilgan).getTime() < chegara) continue
    for (const x of q.moddalar) soni.set(x, (soni.get(x) ?? 0) + 1)
  }
  const top = [...soni.entries()].sort((a, b) => b[1] - a[1] || a[0] - b[0]).slice(0, 5)
  const eng = top[0]?.[1] ?? 1

  return (
    <Card>
      <Sarlavha>7 kunda eng ko'p buzilgan moddalar</Sarlavha>
      {top.length === 0 ? (
        <p className="mt-3 text-sm text-slate-500">Oxirgi 7 kunda bildirishnoma yo'q.</p>
      ) : (
        <ul className="mt-3 space-y-2.5">
          {top.map(([modda, n]) => (
            <li key={modda}>
              <Link to={`/qonun/${modda}`} className="group block">
                <div className="flex items-baseline justify-between text-sm">
                  <span className="font-medium text-slate-800 group-hover:text-brand">{modda}-modda</span>
                  <span className="text-xs text-slate-500 tabular-nums">{n} ta</span>
                </div>
                <div className="mt-1 h-2 rounded-full bg-slate-100">
                  <div className="h-2 rounded-full bg-brand" style={{ width: `${Math.max(6, (n / eng) * 100)}%` }} />
                </div>
              </Link>
            </li>
          ))}
        </ul>
      )}
      <p className="mt-3 text-xs text-slate-400">Bitta bildirishnoma har moddaga bir marta hisoblanadi.</p>
    </Card>
  )
}

function ManbalarHolati({ manbalar }: { manbalar: KuzatuvManbasi[] }) {
  const faol = [...manbalar.filter((x) => x.faol)].sort(
    (a, b) => Number(!!b.oxirgi_xato) - Number(!!a.oxirgi_xato) || a.nomi.localeCompare(b.nomi),
  )
  return (
    <Card>
      <div className="flex items-center justify-between gap-2">
        <Sarlavha>Manbalar holati</Sarlavha>
        <Link to="/manbalar" className="text-sm font-semibold text-brand hover:underline">
          + Manba qo'shish
        </Link>
      </div>
      {faol.length === 0 ? (
        <p className="mt-3 text-sm text-slate-500">Kuzatuvda manba yo'q. Telegram kanal yoki Instagram akkaunt qo'shing.</p>
      ) : (
        <ul className="mt-3 divide-y divide-slate-100">
          {faol.map((x) => (
            <li key={x.id} className="py-2.5">
              <div className="flex items-center gap-2 text-sm">
                <PlatformaIkonka platforma={x.platforma} className="size-4 shrink-0 text-slate-500" />
                <span className="min-w-0 flex-1 truncate font-medium text-slate-900">{x.nomi}</span>
                <span className="shrink-0 text-xs text-slate-500">
                  {x.oxirgi_tekshiruv ? nisbiyVaqt(x.oxirgi_tekshiruv) : 'hali tekshirilmagan'}
                </span>
              </div>
              {x.oxirgi_xato && (
                <div className="mt-1 line-clamp-2 rounded bg-sariq-bg px-2 py-1 text-xs text-sariq" title={x.oxirgi_xato}>
                  ⚠ {x.oxirgi_xato}
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}
