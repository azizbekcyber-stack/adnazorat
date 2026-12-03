// Nazorat paneli (bosh sahifa): qo'mita inspektori uchun bir qarashda holat.
// Faqat mavjud API: /api/monitoring/status, /api/monitoring/alerts (+ /alerts/{id} navbatdagi 10 ta yozuv uchun),
// /api/monitoring/sources. Server bo'lmasa namuna raqamlari ko'rsatilmaydi: hamma raqam serverdan.
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import { SeverityIcon } from '../components/SeverityBadge'
import { PlatformIcon } from '../components/Platform'
import { ScanButton } from '../components/ScanButton'
import { isUnavailable, MOCK, onReconnect } from '../lib/connection'
import { IgLimitReset } from '../components/IgLimitReset'
import { KindBadge } from '../components/PostKind'
import { EmptyState, Card, SectionTitle, ErrorBlock, Loading } from '../components/ui'
import { SEVERITY_CLASS } from '../lib/severity'
import { duration, localTime, relativeTime, num, shortNumber } from '../lib/format'
import {
  getAlert,
  getAlerts,
  filterAlerts,
  getMonitoringStatus,
  setMonitorMode,
  getSources,
  PLATFORM,
  sortAlerts,
  rank,
  onAlertsUpdated,
  reachOf,
  type AlertRow,
  type MonitoringStatus,
  type MonitoringSource,
} from '../lib/monitoring'
import type { Severity } from '../lib/types'
import type { CaseCounts } from '../lib/monitoring'
import { getPostStats, SOURCE_LABEL, KIND_LABEL, type PostStats, type PostSource, type PostKindCount } from '../lib/stats'
import { maskNumbers } from '../lib/mask'

const REFRESH_MS = 30_000
const QUEUE_LIMIT = 10

interface Info {
  rows: AlertRow[]
  sources: MonitoringSource[]
  status: MonitoringStatus | null
  stats: PostStats | null
  counts: CaseCounts | null // server: app/stats.case_counts (Manbalar va Navbat bilan bir xil)
  time: number
}

/** Navbatdagi yozuvning tafsilotidan olinadigan qism: asosiy modda va video vaqt oralig'i. */
interface Detail {
  article: number | null
  articleName: string | null
  range: [number, number] | null
}

export function Panel() {
  const [m, setM] = useState<Info | null>(null)
  const [offline, setOffline] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [tick, setTick] = useState(0) // rejim o'zgarganda darhol qayta yuklash
  const reload = () => setTick((t) => t + 1)

  useEffect(() => {
    let cancelled = false
    const load = async () => {
      try {
        const [b, s, h, st] = await Promise.all([
          getAlerts(),
          getSources(),
          getMonitoringStatus(),
          getPostStats().catch(() => null), // statistika kelmasa, qolgan panel ishlayveradi
        ])
        if (cancelled) return
        // namuna (faqat VITE_MOCK=1) yoki holat kelmadi: oxirgi haqiqiy raqamlar qoladi, soxta raqam yo'q
        if ((b.namuna || s.namuna) && !MOCK) return
        setOffline(false)
        setError(null)
        setM((prev) => ({
          rows: b.bildirishnomalar,
          sources: s.data,
          status: h ?? prev?.status ?? null,
          stats: st ?? prev?.stats ?? null,
          counts: b.sanoqlar,
          time: Date.now(),
        }))
      } catch (e) {
        if (cancelled) return
        // server javob bermadi: ekrandagi oxirgi ma'lumot qoladi (tepada banner); hali ma'lumot bo'lmasa bo'sh holat
        if (isUnavailable(e) || (e instanceof Error && /aloqa yo'q/.test(e.message))) setOffline(true)
        else setError(e instanceof Error ? e.message : String(e))
      }
    }
    load()
    const t = setInterval(load, REFRESH_MS)
    const off = onAlertsUpdated(load)
    const off2 = onReconnect(load) // server qaytdi: darhol yangilanadi
    return () => {
      cancelled = true
      clearInterval(t)
      off()
      off2()
    }
  }, [tick])

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Nazorat paneli</h1>
          {m?.status && <MonitoringRow status={m.status} onChange={reload} />}
        </div>
        <div className="flex flex-col items-end gap-1">
          {(!offline || m) && <ScanButton />}
          {m && <span className="text-xs text-slate-400">Yangilandi: {new Date(m.time).toLocaleTimeString('uz')} · har 30 soniyada</span>}
        </div>
      </div>

      {error && <ErrorBlock>{error}</ErrorBlock>}
      {m?.status && <ApiWarnings status={m.status} />}
      {offline && m === null ? (
        <EmptyState title="Server bilan aloqa yo'q">
          Panel faqat serverdagi haqiqiy ma'lumotni ko'rsatadi. Server ishga tushgach, sahifa o'zi yangilanadi.
        </EmptyState>
      ) : m === null ? (
        !error && <Loading />
      ) : (
        <>
          <Cards m={m} />
          <div className="grid gap-6 lg:grid-cols-3">
            <div className="min-w-0 lg:col-span-2">
              <Queue rows={m.rows} total={m.counts?.navbat.ochiq} working={m.status?.rejim?.rejim === 'avtomatik'} />
            </div>
            <div className="min-w-0 space-y-6">
              <TopReach rows={m.rows} />
              <Articles counts={m.counts} />
              <SourcesStatus sources={m.sources} />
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

/** Instagram tokeni (7 kundan kam qolsa yoki yaroqsiz) va API chegarasi ogohlantirishlari. */
function ApiWarnings({ status }: { status: MonitoringStatus }) {
  const t = status.ig_token
  const api = status.instagram_api
  return (
    <>
      {t?.ogohlantirish && (
        <div role="alert" className="rounded-xl border border-qizil/40 bg-qizil-bg px-4 py-3 text-sm text-slate-800">
          <b className="text-qizil">
            {t.yaroqli === false ? 'Instagram tokeni yaroqsiz' : `Instagram tokeni ${Math.max(0, Math.floor(t.qolgan_kun ?? 0))} kunda tugaydi`}
          </b>
          {t.tugaydi && ` (${localTime(t.tugaydi)})`}. Admin uzoq muddatli tokenni .env dagi IG_ACCESS_TOKEN ga yozishi kerak
          (README: «Instagram tokeni»).
        </div>
      )}
      {api?.cheklangan && (
        <div role="status" className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
          <b>Instagram API vaqtincha cheklangan</b> (ilova sarfi {api.foiz}%).{' '}
          {api.keyingi_urinish && `Keyingi urinish ${localTime(api.keyingi_urinish)} da.`} Manbalar kutilmoqda, xato emas.{' '}
          <IgLimitReset />
        </div>
      )}
      {!api?.cheklangan && (status.sekinlashuv ?? 1) > 1 && (
        <div role="status" className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
          Instagram API sarfi {api?.foiz}%: kuzatuv oralig'i {status.sekinlashuv} marta uzaytirildi.
        </div>
      )}
    </>
  )
}

const INTERVALS = [5, 10, 15, 30, 60]

/** Sarlavha ostida: avtomatik kuzatuv holati va uni yoqish / o'chirish (serverda saqlanadi, audit logga yoziladi). */
function MonitoringRow({ status, onChange }: { status: MonitoringStatus; onChange: () => void }) {
  const mode = status.rejim
  const auto = mode?.rejim === 'avtomatik'
  const [minutes, setMinutes] = useState(mode?.daqiqa && INTERVALS.includes(mode.daqiqa) ? mode.daqiqa : 10)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function change(rejim: 'qolda' | 'avtomatik') {
    setBusy(true)
    setError(null)
    try {
      await setMonitorMode(rejim, rejim === 'avtomatik' ? minutes : undefined)
      onChange()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-sm text-slate-600">
      <span className={`inline-flex items-center gap-1.5 font-medium ${auto ? 'text-yashil' : 'text-slate-600'}`}>
        <span className={`size-2 rounded-full ${auto ? 'bg-yashil' : 'bg-slate-400'}`} />
        {auto ? `Avtomatik kuzatuv: har ${mode!.daqiqa} daqiqa` : "Avtomatik kuzatuv: o'chiq"}
      </span>
      {auto ? (
        <button
          type="button"
          disabled={busy}
          onClick={() => change('qolda')}
          className="rounded-md border border-slate-300 bg-white px-2 py-0.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
        >
          O'chirish
        </button>
      ) : (
        <span className="inline-flex items-center gap-1">
          <select
            aria-label="Oraliq"
            value={minutes}
            onChange={(e) => setMinutes(Number(e.target.value))}
            className="rounded-md border border-slate-300 bg-white px-1 py-0.5 text-xs"
          >
            {INTERVALS.map((x) => (
              <option key={x} value={x}>
                har {x} daqiqa
              </option>
            ))}
          </select>
          <button
            type="button"
            disabled={busy}
            onClick={() => change('avtomatik')}
            className="rounded-md bg-brand px-2 py-0.5 text-xs font-medium text-white hover:opacity-90 disabled:opacity-50"
          >
            Yoqish
          </button>
        </span>
      )}
      {status.oxirgi_tekshiruv && <span>· oxirgi tekshiruv {relativeTime(status.oxirgi_tekshiruv)}</span>}
      {auto && status.ishlayapti && status.keyingi && (
        <span>· keyingisi {new Date(status.keyingi).toLocaleTimeString('uz', { hour: '2-digit', minute: '2-digit' })} da</span>
      )}
      {error && <span className="text-xs text-qizil">{error}</span>}
    </div>
  )
}

// ------------------------------------------------------------------ 4 ta karta

function Cards({ m }: { m: Info }) {
  const active = filterAlerts(m.rows, { holat: 'faol' })
  const red = m.counts?.navbat.ochiq_qizil ?? active.filter((q) => q.daraja === 'QIZIL').length
  const yellow = m.counts?.navbat.ochiq_sariq ?? active.filter((q) => q.daraja === 'SARIQ').length
  const likely = m.counts?.navbat.ehtimol ?? filterAlerts(m.rows, { holat: 'ehtimol' }).length
  const activeSources = m.sources.filter((x) => x.faol)
  const tg = activeSources.filter((x) => x.platforma === 'telegram').length
  const ig = activeSources.filter((x) => x.platforma === 'instagram').length

  return (
    <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
      <LinkCard
        to="/kuzatuv?daraja=QIZIL"
        label="Ko'rib chiqilmagan QIZIL"
        value={red}
        emphasis={red > 0 ? 'border-qizil/50 bg-qizil-bg' : undefined}
        color={red > 0 ? 'text-qizil' : undefined}
        note="Jiddiy shubha: birinchi navbatda"
      />
      <LinkCard
        to="/kuzatuv?daraja=SARIQ"
        label="Ko'rib chiqilmagan SARIQ"
        value={yellow}
        emphasis={yellow > 0 ? 'border-sariq/50 bg-sariq-bg' : undefined}
        color={yellow > 0 ? 'text-sariq' : undefined}
        note="Inspektor tekshiruvi kerak"
      />
      <LinkCard
        to="/kuzatuv?holat=ehtimol"
        label="Yashirin reklama ehtimoli"
        value={likely}
        emphasis={likely > 0 ? 'border-purple-300 bg-purple-50' : undefined}
        color={likely > 0 ? 'text-purple-800' : undefined}
        note="To'lov faktini aniqlash kerak · jarimasiz"
      />
      <PostStatsCard stats={m.stats} />
      <LinkCard
        to="/manbalar"
        label="Faol manbalar"
        value={activeSources.length}
        note={`Telegram ${tg} · Instagram ${ig}`}
      />
    </div>
  )
}

const PERIODS = [
  { key: 'bugun', label: 'Bugun' },
  { key: 'hafta', label: '7 kun' },
  { key: 'jami', label: 'Jami' },
] as const

/** Tekshirilgan postlar: davr bo'yicha jami, manba va tasnif bo'yicha taqsimot (haqiqiy yozuvlardan). */
function PostStatsCard({ stats }: { stats: PostStats | null }) {
  const [period, setPeriod] = useState<(typeof PERIODS)[number]['key']>('bugun')
  const p = stats?.[period]
  const sources = Object.keys(SOURCE_LABEL) as PostSource[]
  const kinds = (Object.keys(KIND_LABEL) as PostKindCount[]).filter(
    (k) => (k !== 'tasnifsiz' && k !== 'yashirin_reklama_ehtimoli') || (p?.turi[k] ?? 0) > 0,
  )
  return (
    <div className="rounded-xl border border-slate-200 bg-white px-4 py-3 shadow-sm">
      <div className="flex items-center justify-between gap-2">
        <div className="text-xs font-medium text-slate-500">Tekshirilgan postlar</div>
        <div className="flex rounded-md bg-slate-100 p-0.5 text-[11px] font-medium" role="group" aria-label="Davr">
          {PERIODS.map((x) => (
            <button
              key={x.key}
              type="button"
              aria-pressed={period === x.key}
              onClick={() => setPeriod(x.key)}
              className={`rounded px-1.5 py-0.5 whitespace-nowrap ${period === x.key ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-500 hover:text-slate-700'}`}
            >
              {x.label}
            </button>
          ))}
        </div>
      </div>
      <div className="mt-0.5 text-3xl font-bold text-slate-900 tabular-nums">{p ? num(p.jami) : '—'}</div>
      {p ? (
        <div className="space-y-0.5 text-xs text-slate-500">
          <div>{sources.map((k) => `${SOURCE_LABEL[k]} ${num(p.manba[k])}`).join(' · ')}</div>
          <div>{kinds.map((k) => `${KIND_LABEL[k]} ${num(p.turi[k])}`).join(' · ')}</div>
        </div>
      ) : (
        <div className="text-xs text-slate-500">Statistika olinmadi</div>
      )}
    </div>
  )
}

function LinkCard({
  to,
  label,
  value,
  note,
  emphasis,
  color,
}: {
  to: string
  label: string
  value: ReactNode
  note: ReactNode
  emphasis?: string
  color?: string
}) {
  return (
    <Link
      to={to}
      className={`block rounded-xl border px-4 py-3 shadow-sm transition hover:-translate-y-0.5 hover:shadow-md ${emphasis ?? 'border-slate-200 bg-white'}`}
    >
      <div className="text-xs font-medium text-slate-500">{label}</div>
      <div className={`mt-0.5 text-3xl font-bold tabular-nums ${color ?? 'text-slate-900'}`}>{value}</div>
      <div className="text-xs text-slate-500">{note}</div>
    </Link>
  )
}

// ------------------------------------------------------------------ navbat (chap, 2/3)

function Queue({ rows, total: serverTotal, working }: { rows: AlertRow[]; total?: number; working: boolean }) {
  const list = sortAlerts(filterAlerts(rows, { holat: 'faol' }), 'ogir').slice(0, QUEUE_LIMIT)
  const detail = useDetails(list)
  const total = serverTotal ?? filterAlerts(rows, { holat: 'faol' }).length

  return (
    <Card className="p-0! sm:p-0!">
      <div className="flex items-center justify-between gap-3 border-b border-slate-100 px-5 py-4">
        <SectionTitle>Navbat: ko'rib chiqilmagan, QIZIL birinchi</SectionTitle>
        {total > 0 && (
          <Link to="/kuzatuv" className="shrink-0 text-sm font-semibold whitespace-nowrap text-brand hover:underline">
            Hammasi ({total}) →
          </Link>
        )}
      </div>
      {list.length === 0 ? (
        <div className="p-5">
          <EmptyState title={working ? "Hozircha bildirishnoma yo'q, kuzatuv ishlamoqda" : "Ko'rib chiqilmagan bildirishnoma yo'q"}>
            Yangi shubhali holat topilsa, shu yerda paydo bo'ladi.
          </EmptyState>
        </div>
      ) : (
        <ul className="divide-y divide-slate-100">
          {list.map((q) => (
            <QueueRow key={q.id} q={q} t={detail[q.id]} />
          ))}
        </ul>
      )}
    </Card>
  )
}

/** Navbatdagi yozuvlarning tafsiloti (asosiy modda, video oralig'i): har id bir marta so'raladi. */
function useDetails(list: AlertRow[]): Record<string, Detail> {
  const [t, setT] = useState<Record<string, Detail>>({})
  const requested = useRef(new Set<string>())
  const key = list.map((q) => q.id).join(',')
  useEffect(() => {
    for (const id of key.split(',').filter(Boolean)) {
      if (requested.current.has(id)) continue
      requested.current.add(id)
      getAlert(id)
        .then(({ data, namuna: sample }) => {
          if (!data || sample) return
          const h = data.hisobot
          const top = rank(h)[0]
          const part = top?.qism != null ? h.video?.reklama_qismlari?.find((x) => x.indeks === top.qism) : undefined
          const quote = top?.iqtiboslar.find((x) => x.modda === top.moddalar[0])
          setT((o) => ({
            ...o,
            [id]: {
              article: top?.moddalar[0] ?? null,
              articleName: quote?.modda_nomi ?? null,
              range: part ? [part.boshlanish_s, part.tugash_s] : null,
            },
          }))
        })
        .catch(() => requested.current.delete(id)) // keyingi yangilanishda yana urinadi
    }
  }, [key])
  return t
}

/** "DeepSeek: deepseek-flash" -> "DeepSeek", "Lokal: qwen3" -> "Lokal", "Qoidalar (zaxira)" o'zgarmaydi. */
const provider = (r?: string) => (r ? r.split(':')[0] : null)

function QueueRow({ q, t }: { q: AlertRow; t?: Detail }) {
  const k = SEVERITY_CLASS[q.daraja]
  const excerpt = maskNumbers(q.parchalar[0] ?? q.matn_boshi.slice(0, 120))
  const m = q.material
  const range = t?.range ?? (m.boshlanish_s !== undefined && m.davomiylik_s !== undefined ? [m.boshlanish_s, m.davomiylik_s] : null)
  const article = t ? t.article : null
  const p = provider(q.tahlil_rejimi)
  return (
    <li className={`flex items-start gap-3 px-4 py-3.5 sm:px-5 ${q.oqilgan ? '' : 'bg-brand-bg/30'}`}>
      <span className={`mt-0.5 flex shrink-0 items-center gap-1 text-xs font-bold sm:w-16 ${k.text}`}>
        <span className="sr-only sm:not-sr-only">{q.daraja}</span>
        <SeverityIcon severity={q.daraja as Severity} className="size-4 sm:order-first" />
      </span>
      <div className="min-w-0 flex-1 space-y-1">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
          <PlatformIcon platform={q.manba.platforma} className="size-4 text-slate-500" />
          <span className="font-semibold text-slate-900">{q.manba.nomi}</span>
          <span className="text-xs text-slate-400">{PLATFORM[q.manba.platforma]}</span>
          {q.demo && <span className="rounded bg-violet-700 px-1.5 py-0.5 text-[10px] font-bold tracking-wide text-white">DEMO</span>}
          <KindBadge classification={q.tasnif} />
          <span className="ml-auto text-xs text-slate-500">{relativeTime(q.yaratilgan)}</span>
        </div>
        <div className="text-sm text-slate-800">{q.sarlavha}</div>
        {excerpt && (
          <div className="line-clamp-1 text-sm text-slate-600">
            <mark className={`rounded px-1 text-slate-900 ${k.mark}`}>«{excerpt}»</mark>
          </div>
        )}
        <div className="flex flex-wrap items-center gap-x-2 text-xs text-slate-500">
          {article !== null ? (
            <Link to={`/qonun/${article}`} className="font-medium text-slate-700 hover:text-brand hover:underline" title={t?.articleName ?? undefined}>
              {article}-modda{t?.articleName ? `: ${t.articleName}` : ''}
            </Link>
          ) : (
            q.moddalar.length > 0 && <span>{q.moddalar.map((x) => `${x}-m.`).join(', ')}</span>
          )}
          {range && (
            <span>
              · video {duration(range[0])}–{duration(range[1])}
            </span>
          )}
          {p && <span>· {p}</span>}
          {q.qamrov?.son != null && (
            <span title={q.qamrov.turi === 'korishlar' ? "Post ko'rishlari" : 'Akkaunt obunachilari'}>
              · {shortNumber(q.qamrov.son)} {q.qamrov.turi === 'korishlar' ? "ko'rish" : 'obunachi'}
            </span>
          )}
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

/** 7 kunda eng ko'p shubha qilingan moddalar: ochiq ishlar chiziqda, tasdiqlanganlar yonida alohida (server sanaydi). */
function Articles({ counts }: { counts: CaseCounts | null }) {
  const top = (counts?.moddalar_7kun ?? []).slice(0, 5)
  const top1 = Math.max(1, ...top.map((x) => x.shubha))

  return (
    <Card>
      <SectionTitle>7 kunda eng ko'p shubha qilingan moddalar</SectionTitle>
      {top.length === 0 ? (
        <p className="mt-3 text-sm text-slate-500">Oxirgi 7 kunda ochiq yoki tasdiqlangan ish yo'q.</p>
      ) : (
        <ul className="mt-3 space-y-2.5">
          {top.map((x) => (
            <li key={x.modda}>
              <Link to={`/qonun/${x.modda}`} className="group block">
                <div className="flex items-baseline justify-between gap-2 text-sm">
                  <span className="font-medium text-slate-800 group-hover:text-brand">{x.modda}-modda</span>
                  <span className="text-xs text-slate-500 tabular-nums">{x.shubha} ta shubha</span>
                </div>
                <div className="mt-1 flex items-center gap-2">
                  <div className="h-2 flex-1 rounded-full bg-slate-100">
                    {x.shubha > 0 && (
                      <div className="h-2 rounded-full bg-sariq" style={{ width: `${Math.max(6, (x.shubha / top1) * 100)}%` }} />
                    )}
                  </div>
                  <span
                    className={`w-24 shrink-0 text-right text-xs tabular-nums ${x.tasdiqlangan > 0 ? 'font-semibold text-qizil' : 'text-slate-400'}`}
                  >
                    {x.tasdiqlangan} tasdiqlangan
                  </span>
                </div>
              </Link>
            </li>
          ))}
        </ul>
      )}
      <p className="mt-3 text-xs text-slate-400">
        Bitta bildirishnoma har moddaga bir marta. Bekor qilingan va «Asossiz» deb topilganlar sanalmaydi.
      </p>
    </Card>
  )
}

/** Eng ko'p ko'rilgan ochiq ishlar: qamrov bo'yicha (ko'rishlar, yo'q bo'lsa obunachilar). Darajani o'zgartirmaydi. */
function TopReach({ rows }: { rows: AlertRow[] }) {
  const top = filterAlerts(rows, { holat: 'faol' })
    .filter((q) => reachOf(q) > 0)
    .sort((a, b) => reachOf(b) - reachOf(a))
    .slice(0, 5)
  if (top.length === 0) return null
  return (
    <Card>
      <SectionTitle>Eng ko'p ko'rilgan ochiq ishlar</SectionTitle>
      <ul className="mt-3 divide-y divide-slate-100">
        {top.map((q) => (
          <li key={q.id}>
            <Link to={`/kuzatuv/${q.id}`} className="group flex items-center gap-2 py-2 text-sm">
              <SeverityIcon severity={q.daraja} className={`size-4 shrink-0 ${SEVERITY_CLASS[q.daraja].text}`} />
              <span className="min-w-0 flex-1 truncate font-medium text-slate-800 group-hover:text-brand">{q.manba.nomi}</span>
              <span className="shrink-0 text-xs text-slate-500 tabular-nums">
                {shortNumber(reachOf(q))} {q.qamrov?.turi === 'korishlar' ? "ko'rish" : 'obunachi'}
              </span>
            </Link>
          </li>
        ))}
      </ul>
      <p className="mt-2 text-xs text-slate-400">Qamrov navbat tartibini belgilaydi, xavf darajasini emas.</p>
    </Card>
  )
}

function SourcesStatus({ sources }: { sources: MonitoringSource[] }) {
  const active = [...sources.filter((x) => x.faol)].sort(
    (a, b) => Number(!!b.oxirgi_xato) - Number(!!a.oxirgi_xato) || a.nomi.localeCompare(b.nomi),
  )
  return (
    <Card>
      <div className="flex items-center justify-between gap-2">
        <SectionTitle>Manbalar holati</SectionTitle>
        <Link to="/manbalar" className="text-sm font-semibold text-brand hover:underline">
          + Manba qo'shish
        </Link>
      </div>
      {active.length === 0 ? (
        <p className="mt-3 text-sm text-slate-500">Kuzatuvda manba yo'q. Telegram kanal yoki Instagram akkaunt qo'shing.</p>
      ) : (
        <ul className="mt-3 divide-y divide-slate-100">
          {active.map((x) => (
            <li key={x.id} className="py-2.5">
              <div className="flex items-center gap-2 text-sm">
                <PlatformIcon platform={x.platforma} className="size-4 shrink-0 text-slate-500" />
                <span className="min-w-0 flex-1 truncate font-medium text-slate-900">{x.nomi}</span>
                <span className="shrink-0 text-xs text-slate-500">
                  {x.oxirgi_tekshiruv ? relativeTime(x.oxirgi_tekshiruv) : 'hali tekshirilmagan'}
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
