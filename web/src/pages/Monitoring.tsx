// Kuzatuv: tizim o'zi kuzatadigan manbalarda topilgan qoidabuzarliklar (bildirishnomalar) va manbalar ro'yxati.
import { isUnavailable, onReconnect } from '../lib/connection'
import { useEffect, useState, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router'
import { SeverityIcon } from '../components/SeverityBadge'
import { Creative } from '../components/Creative'
import { SourceManager } from '../components/SourceManager'
import { TvChannels } from '../components/TvChannels'
import { PlatformIcon } from '../components/Platform'
import { KindBadge, KindReason, KindButtons } from '../components/PostKind'
import { EmptyState, Card, INPUT, Button, ErrorBlock, Loading } from '../components/ui'
import { getMeta } from '../lib/api'
import { SEVERITY_CLASS } from '../lib/severity'
import { duration, relativeTime, shortNumber, num } from '../lib/format'
import {
  ALERT_STATUS,
  ALERT_STATUS_CLASS,
  getAlerts,
  filterAlerts,
  markAllRead,
  getSources,
  MATERIAL,
  NATIVE,
  DELETED_NOTE,
  getPlainPosts,
  PLATFORM,
  sortAlerts,
  onAlertsUpdated,
  type AlertFilter,
  type AlertRow,
  type MonitoringSource,
  type PlainPost,
  type Platform,
  type SortOrder,
} from '../lib/monitoring'
import type { Meta } from '../lib/metaFallback'
import type { Severity } from '../lib/types'
import { maskNumbers } from '../lib/mask'
import { SourceCases } from '../components/SourceCases'
import { byOpenCases } from '../lib/monitoring'

/** section berilsa (menyudagi Navbat yoki Manbalar), faqat shu bo'lim ko'rinadi, ichki tablar yashiriladi. */
export function MonitoringPage({ section }: { section?: 'bildirishnomalar' | 'manbalar' } = {}) {
  const [sp, setSp] = useSearchParams()
  const tab = section ?? (sp.get('tab') === 'manbalar' ? 'manbalar' : 'bildirishnomalar')
  const [rows, setRows] = useState<AlertRow[] | null>(null)
  const [sources, setSources] = useState<MonitoringSource[] | null>(null)
  const [sample, setSample] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    const load = () => {
      getAlerts()
        .then((r) => {
          if (cancelled) return
          setRows(r.bildirishnomalar)
          setSample(r.namuna)
          setError(null)
        })
        // server javob bermasa: ekrandagi ro'yxat qoladi, tepada banner (xato bloki emas)
        .catch((e) => !cancelled && !isUnavailable(e) && setError(e instanceof Error ? e.message : String(e)))
      getSources()
        .then((r) => !cancelled && setSources(r.data))
        .catch(() => {})
    }
    load()
    const t = setInterval(load, 20_000) // yangi bildirishnomalar o'zi paydo bo'ladi
    const off = onAlertsUpdated(load)
    const off2 = onReconnect(load)
    return () => {
      cancelled = true
      clearInterval(t)
      off()
      off2()
    }
  }, [])

  const set = (k: string, v: string) => {
    if (k === '*') return setSp({}, { replace: true })
    const n = new URLSearchParams(sp)
    if (v) n.set(k, v)
    else n.delete(k)
    setSp(n, { replace: true })
  }

  const unread = rows?.filter((q) => !q.oqilgan).length ?? 0

  return (
    <div className="space-y-5">
      {/* Bo'limlar (menyudan bitta bo'lim ochilganda yashirin) */}
      <div className={`flex gap-1 border-b border-slate-200 ${section ? 'hidden' : ''}`}>
        <TabButton active={tab === 'bildirishnomalar'} onClick={() => setSp({}, { replace: true })}>
          Bildirishnomalar
          {unread > 0 && (
            <span className="rounded-full bg-qizil px-1.5 py-0.5 text-xs leading-none font-bold text-white">{unread}</span>
          )}
        </TabButton>
        <TabButton active={tab === 'manbalar'} onClick={() => setSp({ tab: 'manbalar' }, { replace: true })}>
          Kuzatuvdagi manbalar
          {sources && <span className="text-slate-400">{sources.length}</span>}
        </TabButton>
      </div>

      {error && <ErrorBlock>{error}</ErrorBlock>}

      {tab === 'bildirishnomalar' ? (
        rows === null ? (
          !error && <Loading />
        ) : (
          <AlertGrid rows={rows} sources={sources ?? []} sample={sample} sp={sp} set={set} />
        )
      ) : sources === null ? (
        <Loading />
      ) : (
        <div className="space-y-5">
          <SourceManager sources={sources} sample={sample} />
          <TvChannels />
          <SourceList sources={sources} />
        </div>
      )}
    </div>
  )
}

function TabButton({ active, onClick, children }: { active: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`-mb-px flex items-center gap-2 border-b-2 px-3 py-2.5 text-sm font-semibold transition ${
        active ? 'border-brand text-brand' : 'border-transparent text-slate-600 hover:text-slate-900'
      }`}
    >
      {children}
    </button>
  )
}

// ------------------------------------------------------------------ bildirishnomalar

const STATUSES: { k: string; label: string }[] = [
  { k: 'faol', label: "Ko'rib chiqilmagan" },
  { k: 'ehtimol', label: 'Yashirin reklama ehtimoli' },
  { k: 'yangi', label: 'Faqat yangilari' },
  { k: 'korilmoqda', label: "Ko'rib chiqilmoqda" },
  { k: 'tasdiqlangan', label: 'Tasdiqlangan' },
  { k: 'rad_etilgan', label: 'Asossiz deb topilgan' },
  { k: 'bekor_qilindi', label: 'Tizim bekor qilgan' },
  { k: 'hammasi', label: 'Hammasi' },
]

const SORT_OPTIONS: Record<SortOrder, string> = {
  yangi: 'Eng yangisi',
  ogir: "Eng og'iri (keyin qamrov)",
  auditoriya: "Ko'p ko'rilgani",
}

function AlertGrid({
  rows,
  sources,
  sample,
  sp,
  set,
}: {
  rows: AlertRow[]
  sources: MonitoringSource[]
  sample: boolean
  sp: URLSearchParams
  set: (k: string, v: string) => void
}) {
  const [marking, setMarking] = useState(false)
  const statusParam = sp.get('holat') ?? 'faol'
  const order = (sp.get('tartib') as SortOrder) || 'ogir' // QIZIL birinchi (inspektor navbati)
  const f: AlertFilter = {
    holat: statusParam === 'hammasi' ? undefined : (statusParam as AlertFilter['holat']),
    platforma: (sp.get('platforma') as Platform) || undefined,
    daraja: (sp.get('daraja') as Severity) || undefined,
    q: sp.get('q') || undefined,
    tur: sp.get('tur') === 'reklama' || sp.get('tur') === 'noaniq' ? (sp.get('tur') as AlertFilter['tur']) : undefined,
  }
  const plainMode = sp.get('tur') === 'oddiy'
  const sourceId = sp.get('manba')
  const source = sourceId ? sources.find((m) => m.id === sourceId) : undefined
  const primary = sourceId ? rows.filter((q) => q.manba.id === sourceId) : rows
  const visible = sortAlerts(filterAlerts(primary, f), order)
  const unread = rows.filter((q) => !q.oqilgan)
  // Sonlar: boshqa filtrlar saqlangan holda shu tanlov qancha beradi.
  const statusCounts = (k: string) => filterAlerts(primary, { ...f, holat: k === 'hammasi' ? undefined : (k as AlertFilter['holat']) }).length
  const platformCounts = (p?: Platform) => filterAlerts(primary, { ...f, platforma: p }).length
  const platforms = (Object.keys(PLATFORM) as Platform[]).filter((p) => primary.some((q) => q.manba.platforma === p))
  const hasFilter = statusParam !== 'faol' || f.platforma || f.daraja || f.q || f.tur || plainMode || sourceId || order !== 'ogir'

  async function all() {
    setMarking(true)
    try {
      await markAllRead(rows, sample)
    } finally {
      setMarking(false)
    }
  }

  return (
    <div className="space-y-4">
      {/* Platformalar: asosiy filtr, ochiq turadi */}
      <div className="-mx-4 overflow-x-auto px-4 sm:mx-0 sm:px-0">
        <div className="flex gap-2" role="group" aria-label="Platforma">
          <Chip active={!f.platforma} onClick={() => set('platforma', '')} count={platformCounts(undefined)}>
            Hammasi
          </Chip>
          {platforms.map((p) => (
            <Chip key={p} active={f.platforma === p} onClick={() => set('platforma', p)} count={platformCounts(p)}>
              <PlatformIcon platform={p} />
              {PLATFORM[p]}
            </Chip>
          ))}
        </div>
      </div>

      {/* Qolgan filtrlar: bitta qatorda */}
      <div className="flex flex-wrap items-center gap-2">
        <div className="relative min-w-52 flex-1 sm:max-w-xs">
          <svg viewBox="0 0 24 24" className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-slate-400" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden>
            <circle cx="11" cy="11" r="7" />
            <path d="M20 20l-3.5-3.5" />
          </svg>
          <input
            type="search"
            value={sp.get('q') ?? ''}
            onChange={(e) => set('q', e.target.value)}
            placeholder="Manba yoki so'z bo'yicha qidirish"
            className={`${INPUT} pl-9`}
          />
        </div>
        <Select label="Holat" value={statusParam} onChange={(v) => set('holat', v === 'faol' ? '' : v)}>
          {STATUSES.map((h) => (
            <option key={h.k} value={h.k}>
              {h.label} ({statusCounts(h.k)})
            </option>
          ))}
        </Select>
        <Select label="Post turi" value={sp.get('tur') ?? ''} onChange={(v) => set('tur', v)}>
          <option value="">Reklama va noaniq</option>
          <option value="reklama">Faqat reklama</option>
          <option value="noaniq">Faqat noaniq</option>
          <option value="oddiy">Oddiy postlar (tahlil qilinmagan)</option>
        </Select>
        <Select label="Daraja" value={f.daraja ?? ''} onChange={(v) => set('daraja', v)}>
          <option value="">Barcha darajalar</option>
          <option value="QIZIL">Faqat QIZIL</option>
          <option value="SARIQ">Faqat SARIQ</option>
        </Select>
        <Select label="Tartib" value={order} onChange={(v) => set('tartib', v === 'ogir' ? '' : v)}>
          {Object.entries(SORT_OPTIONS).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </Select>
        {unread.length > 0 && (
          <Button variant="oddiy" className="ml-auto" loading={marking} onClick={all}>
            Hammasini o'qilgan qilish
          </Button>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-slate-500">
        <span>
          {plainMode ? (
            "Oddiy postlar: tasnif bo'yicha reklama emas, tahlil qilinmagan"
          ) : (
            <>
              <span className="font-semibold text-slate-800">{visible.length}</span> ta bildirishnoma
            </>
          )}
          {source && (
            <>
              {' '}
              · faqat <span className="font-semibold text-slate-800">{source.nomi}</span>
            </>
          )}
        </span>
        {hasFilter && (
          <button type="button" onClick={() => set('*', '')} className="font-medium text-brand hover:underline">
            Filtrlarni tozalash
          </button>
        )}
      </div>

      {plainMode ? (
        <PlainPostList platform={f.platforma} q={f.q} sample={sample} />
      ) : visible.length === 0 ? (
        <EmptyState title={statusParam === 'faol' && !hasFilter ? "Ko'rib chiqilmagan bildirishnoma yo'q" : "Bu filtr bo'yicha bildirishnoma yo'q"}>
          Tizim kuzatishda davom etmoqda. Yangi shubhali holat topilsa, shu yerda paydo bo'ladi.
        </EmptyState>
      ) : (
        <ul className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {visible.map((q) => (
            <AlertCard key={q.id} q={q} />
          ))}
        </ul>
      )}
    </div>
  )
}

/** Oddiy postlar: tasnif bo'yicha reklama emas, tahlil qilinmagan. Inspektor "Bu reklama" desa tahlil qilinadi. */
function PlainPostList({ platform, q, sample }: { platform?: Platform; q?: string; sample: boolean }) {
  const [list, setList] = useState<PlainPost[] | null>(null)
  useEffect(() => {
    let cancelled = false
    const load = () =>
      getPlainPosts()
        .then((r) => !cancelled && setList(r))
        .catch(() => !cancelled && setList([]))
    load()
    const off = onAlertsUpdated(load)
    return () => {
      cancelled = true
      off()
    }
  }, [])
  if (list === null) return <Loading />
  const needle = (q ?? '').trim().toLowerCase()
  const visible = list.filter(
    (r) =>
      (!platform || r.platforma === platform) &&
      (!needle || [r.manba.nomi, r.kanal, r.kirish.caption, r.tasnif.sabab].join(' ').toLowerCase().includes(needle)),
  )
  if (visible.length === 0)
    return (
      <EmptyState title="Oddiy post yo'q">
        Reklama emas deb topilgan postlar shu yerda sababi bilan ko'rinadi. Ular tahlil qilinmaydi.
      </EmptyState>
    )
  return (
    <Card className="overflow-hidden p-0! sm:p-0!">
      <ul className="divide-y divide-slate-100">
        {visible.map((r) => (
          <li key={r.id} className="flex flex-col gap-2 px-4 py-3.5 sm:px-5">
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
              <PlatformIcon platform={r.platforma} className="size-4 text-slate-500" />
              <span className="font-semibold text-slate-900">{r.manba.nomi}</span>
              <KindBadge classification={{ ...r.tasnif, inspektor_turi: r.inspektor_turi }} level={r.hisobot?.daraja} />
              {r.demo && <span className="rounded bg-violet-700 px-1.5 py-0.5 text-[10px] font-bold text-white">DEMO</span>}
              <span className="ml-auto text-xs text-slate-500">{relativeTime(r.vaqt)}</span>
            </div>
            {r.kirish.caption && <p className="line-clamp-2 text-sm text-slate-700">{maskNumbers(r.kirish.caption)}</p>}
            <KindReason classification={r.tasnif} />
            <div className="flex flex-wrap items-center gap-3">
              <KindButtons
                classification={{ ...r.tasnif, inspektor_turi: r.inspektor_turi }}
                post={{ platforma: r.platforma, kanal: r.kanal, post_id: r.post_id }}
                sample={sample}
              />
              {r.qayta_tahlil && (
                <Link to={`/natija/${r.qayta_tahlil.hisobot}`} className="text-xs font-semibold text-brand hover:underline">
                  Tahlil: {r.qayta_tahlil.daraja} →
                </Link>
              )}
              {r.havola && (
                <a href={r.havola} target="_blank" rel="noreferrer" className="ml-auto text-xs font-medium text-slate-500 hover:text-brand hover:underline">
                  Asl post ↗
                </a>
              )}
            </div>
          </li>
        ))}
      </ul>
    </Card>
  )
}

function Chip({ active, onClick, count, children }: { active: boolean; onClick: () => void; count: number; children: ReactNode }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={active}
      className={`flex shrink-0 items-center gap-1.5 rounded-full border px-3.5 py-1.5 text-sm font-medium whitespace-nowrap transition ${
        active ? 'border-slate-900 bg-slate-900 text-white' : 'border-slate-300 bg-white text-slate-700 hover:border-slate-400 hover:bg-slate-50'
      }`}
    >
      {children}
      <span className={`text-xs tabular-nums ${active ? 'text-white/70' : 'text-slate-400'}`}>{count}</span>
    </button>
  )
}

function Select({ label, value, onChange, children }: { label: string; value: string; onChange: (v: string) => void; children: ReactNode }) {
  return (
    <select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)} className={`${INPUT} w-auto!`}>
      {children}
    </select>
  )
}

/** Bildirishnoma kartasi: kreativ, manba, nima buzilgani, qoidabuzar so'zlar, moddalar. */
function AlertCard({ q }: { q: AlertRow }) {
  const k = SEVERITY_CLASS[q.daraja]
  const m = q.material
  return (
    <li className="min-w-0">
      <Link
        to={`/kuzatuv/${q.id}`}
        className={`group flex h-full flex-col overflow-hidden rounded-2xl border bg-white shadow-sm transition hover:-translate-y-0.5 hover:shadow-md ${
          q.oqilgan ? 'border-slate-200' : 'border-brand/40 ring-1 ring-brand/20'
        }`}
      >
        <div className="relative">
          <Creative material={m} platform={q.manba.platforma} text={q.matn_boshi} className="aspect-[16/10]" />
          {q.toifa === NATIVE ? (
            <span className="absolute top-3 left-3 rounded-md bg-purple-700 px-2 py-1 text-xs font-bold text-white shadow-sm">
              YASHIRIN REKLAMA EHTIMOLI
            </span>
          ) : (
            <span className={`absolute top-3 left-3 inline-flex items-center gap-1 rounded-md bg-white/95 px-2 py-1 text-xs font-bold shadow-sm ${k.text}`}>
              <SeverityIcon severity={q.daraja} className="size-3.5" />
              {q.daraja}
            </span>
          )}
          {!q.oqilgan && (
            <span className="absolute top-3 right-3 rounded-md bg-brand px-2 py-1 text-xs font-semibold text-white shadow-sm">Yangi</span>
          )}
          <span className="absolute bottom-3 left-3 rounded-md bg-slate-900/75 px-2 py-0.5 text-xs font-medium text-white">
            {MATERIAL[m.tur]}
            {m.davomiylik_s !== undefined && ` · ${duration(m.davomiylik_s)}`}
            {m.efir && ` · ${m.efir}`}
          </span>
          {m.video_qolda && (
            <span className="absolute right-3 bottom-3 rounded-md bg-amber-500 px-2 py-0.5 text-xs font-semibold text-white">
              Video qo'lda yuklansin
            </span>
          )}
        </div>

        <div className="flex flex-1 flex-col gap-2.5 p-4">
          <div className="flex items-center gap-2 text-sm">
            <span className="flex size-7 shrink-0 items-center justify-center rounded-full bg-slate-100 text-slate-700">
              <PlatformIcon platform={q.manba.platforma} />
            </span>
            <span className="min-w-0 truncate">
              <span className="font-semibold text-slate-800">{q.manba.nomi}</span>
              {q.qamrov?.son != null ? (
                <span className="text-slate-500" title={q.qamrov.turi === 'korishlar' ? "Post ko'rishlari" : 'Akkaunt obunachilari'}>
                  {' '}
                  · {shortNumber(q.qamrov.son)} {q.qamrov.turi === 'korishlar' ? "ko'rish" : 'obunachi'}
                </span>
              ) : (
                q.manba.auditoriya !== null && <span className="text-slate-500"> · {shortNumber(q.manba.auditoriya)}</span>
              )}
            </span>
            {q.demo && (
              <span className="shrink-0 rounded bg-violet-700 px-1.5 py-0.5 text-[10px] font-bold tracking-wide text-white">DEMO</span>
            )}
            {q.ommaviy && (
              <span className="shrink-0 rounded bg-slate-800 px-1.5 py-0.5 text-[10px] font-semibold text-white" title={`Ommaviy tekshiruv #${q.ommaviy}`}>
                Ommaviy
              </span>
            )}
            <span className="ml-auto shrink-0 text-xs text-slate-500">{relativeTime(q.yaratilgan)}</span>
          </div>

          <h3 className={`line-clamp-2 leading-snug ${q.oqilgan ? 'font-medium text-slate-800' : 'font-semibold text-slate-900'}`}>
            {q.sarlavha}
          </h3>
          {q.tasnif && (
            <div className="flex items-start gap-2">
              <KindBadge classification={q.tasnif} className="shrink-0" />
              <KindReason classification={q.tasnif} className="line-clamp-2" />
            </div>
          )}

          {q.parchalar.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {q.parchalar.map((p) => (
                <mark key={p} className={`rounded px-1.5 py-0.5 text-xs text-slate-900 ${k.mark}`}>
                  {maskNumbers(p)}
                </mark>
              ))}
            </div>
          )}

          <div className="mt-auto flex flex-wrap items-center gap-1.5 border-t border-slate-100 pt-3 text-xs">
            <span className="text-slate-500">
              {q.moddalar.slice(0, 3).map((x) => `${x}-m.`).join(', ')}
              {q.moddalar.length > 3 && ` +${q.moddalar.length - 3}`}
            </span>
            {q.topilmalar > 1 && <span className="text-slate-500">· {q.topilmalar} ta topilma</span>}
            {q.tahlil_rejimi && <span className="text-slate-400">· {q.tahlil_rejimi}</span>}
            {!!q.taxminlar && <span className="text-slate-400">· {q.taxminlar} tekshirilmagan taxmin</span>}
            <span className="ml-auto flex gap-1.5">
              {q.asl_post?.holat === 'ochirilgan' && (
                <span className="rounded bg-slate-900 px-1.5 py-0.5 font-medium text-white" title={DELETED_NOTE}>
                  post o'chirilgan · dalil saqlangan
                </span>
              )}
              {q.takroriy > 0 && <span className="rounded bg-sariq-bg px-1.5 py-0.5 font-medium text-sariq">takroriy</span>}
              {q.holat !== 'yangi' && (
                <span className={`rounded px-1.5 py-0.5 font-medium ${ALERT_STATUS_CLASS[q.holat]}`}>{ALERT_STATUS[q.holat]}</span>
              )}
            </span>
          </div>
        </div>
      </Link>
    </li>
  )
}

// ------------------------------------------------------------------ manbalar

function SourceList({ sources }: { sources: MonitoringSource[] }) {
  const [meta, setMeta] = useState<Meta | null>(null)
  useEffect(() => {
    getMeta().then(setMeta)
  }, [])
  const kind = (t: string) => meta?.kanal_turlari[t] ?? t
  const order = [...sources].sort(byOpenCases)
  const total = sources.reduce((s, m) => s + m.tekshirilgan, 0)

  return (
    <div className="space-y-4">
      <p className="text-sm text-slate-600">
        30 kunda <span className="font-semibold text-slate-900">{num(total)}</span> ta material tahlil qilindi{' '}
        <span className="text-slate-500">(faqat kuzatuvdagi manbalar; havola tekshiruvlari Tarix'da)</span>. Ochiq ishlar
        ko'p manbalar yuqorida.
      </p>
      <Card className="overflow-hidden p-0! sm:p-0!">
        <ul className="divide-y divide-slate-100">
          {order.map((m) => (
            <li key={m.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3 sm:px-5">
              <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-slate-700">
                <PlatformIcon platform={m.platforma} className="size-5" />
              </span>
              <div className="min-w-0 flex-1 basis-52">
                <Link to={`/manba/${m.id}`} className="font-semibold break-words text-slate-900 hover:text-brand hover:underline">
                  {m.nomi}
                </Link>
                <div className="text-sm break-words text-slate-500">
                  {PLATFORM[m.platforma]}
                  {m.handle && ` · ${m.handle}`} · {kind(m.tur)}
                  {m.auditoriya !== null && ` · ${shortNumber(m.auditoriya)} obunachi`}
                </div>
              </div>
              <div className="text-sm text-slate-500 tabular-nums">
                {num(m.tekshirilgan)} material · {relativeTime(m.oxirgi_tekshiruv)}
              </div>
              <div className="ml-auto sm:w-56 sm:text-right">
                <SourceCases m={m} className="sm:items-end" />
              </div>
            </li>
          ))}
        </ul>
      </Card>
      <p className="text-xs text-slate-500">
        Televizor: efir yozuvi kadrlari (OCR) va diktor nutqi bo'yicha tekshiriladi. Instagram,
        TikTok va YouTube: ochiq postlar, story va videolar. Telegram: ochiq kanal sahifasi (t.me/s/).
      </p>
    </div>
  )
}
