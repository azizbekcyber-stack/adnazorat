// Kanal tarixi: kanalning oxirgi postlari skanerlanadi. Asosiy dalil: bir xil shoshirish iborasi ko'p kunda.
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { useSearchParams } from 'react-router'
import { SeverityBadge, SeverityIcon } from '../components/SeverityBadge'
import { EmptyState, Card, INPUT, Field, PageHeader, SectionTitle, Spinner, Stat, Button, ErrorBlock } from '../components/ui'
import { startChannelScan, getChannelScan, getMeta } from '../lib/api'
import { SEVERITY_CLASS } from '../lib/severity'
import { SEVERITY_TEXT, percent, date } from '../lib/format'
import type { Meta } from '../lib/metaFallback'
import { MOCK } from '../lib/connection'
import type { Severity, ChannelScan } from '../lib/types'

const SAMPLE_ID = 'namuna'
const SEVERITIES: Severity[] = ['QIZIL', 'SARIQ', 'YASHIL']
const STATUS_TEXT: Record<string, string> = {
  kutilmoqda: 'Navbatda…',
  ishlamoqda: "Postlar yuklanmoqda va tekshirilmoqda…",
}

export function ChannelHistoryPage() {
  const [params, setParams] = useSearchParams()
  const jobId = params.get('skaner')
  const [channel, setChannel] = useState('')
  const [limit, setLimit] = useState(40)
  const [source, setSource] = useState('auto')
  const [serverJob, setJob] = useState<ChannelScan | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [starting, setStarting] = useState(false)
  const [seconds, setSeconds] = useState(0)
  const [sampleChannel, setSampleChannel] = useState<ChannelScan | null>(null) // VITE_MOCK=1 only
  useEffect(() => {
    if (MOCK && jobId === SAMPLE_ID) void (import.meta.env.VITE_MOCK === '1' ? import('../lib/mock') : Promise.reject(new Error('namuna faqat VITE_MOCK=1 da'))).then((m) => setSampleChannel(m.sampleChannel))
  }, [jobId])

  // Skaner holatini har 1,5 soniyada so'rash ("tayyor" yoki "xato" bo'lguncha).
  useEffect(() => {
    if (!jobId || jobId === SAMPLE_ID) return
    let cancelled = false
    let t: ReturnType<typeof setTimeout>
    const started = Date.now()
    const poll = async () => {
      try {
        const j = await getChannelScan(jobId)
        if (cancelled) return
        setJob(j)
        setSeconds(Math.round((Date.now() - started) / 1000))
        if (j.holat === 'kutilmoqda' || j.holat === 'ishlamoqda') t = setTimeout(poll, 1500)
      } catch (e) {
        if (!cancelled) setError(e instanceof Error ? e.message : String(e))
      }
    }
    poll()
    return () => {
      cancelled = true
      clearTimeout(t)
    }
  }, [jobId])

  async function start(e: FormEvent) {
    e.preventDefault()
    if (!channel.trim()) return
    setStarting(true)
    setError(null)
    setJob(null)
    try {
      const j = await startChannelScan(channel.trim(), limit, source)
      setJob(j)
      setSeconds(0)
      setParams({ skaner: j.id })
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setStarting(false)
    }
  }

  const job = jobId === SAMPLE_ID ? (MOCK ? sampleChannel : null) : serverJob
  const running = job !== null && (job.holat === 'kutilmoqda' || job.holat === 'ishlamoqda')

  return (
    <div className="space-y-5">
      <PageHeader
        title="Kanal tarixi"
        description="Bitta post emas, kanalning oxirgi postlari: shubhali postlar ulushi va takroriy «faqat bugun»."
      />

      <Card>
        <form onSubmit={start} className="grid items-end gap-3 sm:grid-cols-[1fr_auto_auto_auto]">
          <Field label="Telegram kanal">
            <input
              value={channel}
              onChange={(e) => setChannel(e.target.value)}
              placeholder="@kanal_nomi yoki https://t.me/kanal_nomi"
              className={`${INPUT} text-base`}
            />
          </Field>
          <Field label="Postlar">
            <select value={limit} onChange={(e) => setLimit(Number(e.target.value))} className={INPUT}>
              {[20, 40, 100, 200].map((n) => (
                <option key={n} value={n}>
                  oxirgi {n}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Manba">
            <select value={source} onChange={(e) => setSource(e.target.value)} className={INPUT}>
              <option value="auto">Avtomatik</option>
              <option value="internet">Faqat internet</option>
              <option value="kesh">Faqat kesh</option>
            </select>
          </Field>
          <Button type="submit" disabled={!channel.trim() || running} loading={starting} className="py-2.5">
            Skanerlash
          </Button>
        </form>
        {MOCK && !job && !jobId && (
          <p className="mt-3 text-sm text-slate-500">
            Server ishlamasa{' '}
            <button type="button" onClick={() => setParams({ skaner: SAMPLE_ID })} className="font-medium text-brand hover:underline">
              namuna natijani ko'ring
            </button>
            .
          </p>
        )}
      </Card>

      {error && <ErrorBlock title="Skaner ishlamadi">{error}</ErrorBlock>}

      {running && (
        <Card className="flex items-center gap-4">
          <Spinner className="size-8 text-brand" />
          <div>
            <p className="font-semibold">
              @{job.kanal}: {STATUS_TEXT[job.holat]}
            </p>
            <p className="text-sm text-slate-500">
              {seconds} soniya · oxirgi {job.limit} ta post. Bir necha soniyadan bir daqiqagacha davom etadi.
            </p>
          </div>
        </Card>
      )}

      {job?.holat === 'xato' && <ErrorBlock title={`@${job.kanal} skanerlanmadi`}>{job.xato}</ErrorBlock>}

      {job?.holat === 'tayyor' && job.natija && <ScanResult job={job} />}

      {!job && !jobId && !error && (
        <EmptyState title="Kanal nomini kiriting">
          Masalan, do'kon yoki e'lonlar kanali. Ochiq kanallar internetdan, yig'ilganlari keshdan o'qiladi.
        </EmptyState>
      )}
    </div>
  )
}

function ScanResult({ job }: { job: ChannelScan }) {
  const n = job.natija!
  const [meta, setMeta] = useState<Meta | null>(null)
  const [filter, setFilter] = useState<Severity | null>(null)
  const listRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    getMeta().then(setMeta)
  }, [])

  const ruleName = (id: string) => meta?.qoidalar.find((q) => q.id === id)?.nomi ?? id
  const rules = Object.entries(n.qoidalar).sort((a, b) => b[1] - a[1])
  const maxRule = Math.max(1, ...rules.map(([, v]) => v))
  const severityTotal = SEVERITIES.reduce((s, d) => s + (n.daraja[d] ?? 0), 0)
  const posts = filter ? n.postlar_royxati.filter((p) => p.daraja === filter) : n.postlar_royxati
  const channelKind = n.kanal_turi ? (meta?.kanal_turlari[n.kanal_turi] ?? n.kanal_turi) : null

  return (
    <div className="space-y-5">
      {/* Sarlavha */}
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <h2 className="text-xl font-bold">@{job.kanal}</h2>
        {(n.kanal_nomi || channelKind) && (
          <span className="text-slate-600">{[n.kanal_nomi, channelKind].filter(Boolean).join(' · ')}</span>
        )}
        <span
          className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${
            n.manba === 'internet' ? 'bg-brand-bg text-brand' : 'bg-slate-100 text-slate-600'
          }`}
        >
          {n.manba === 'internet' ? 'Internetdan' : 'Keshdan'}
        </span>
      </div>
      {n.manba === 'kesh' && job.xato?.startsWith('internet') && (
        <p className="-mt-3 text-sm text-slate-500">Internet orqali o'qib bo'lmadi, oldin yig'ilgan postlar ishlatildi.</p>
      )}

      {/* Asosiy raqamlar */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Postlar" value={n.postlar} />
        <Stat label="Reklama postlari" value={n.reklama_postlar} note={n.postlar ? percent(n.reklama_postlar / n.postlar) : undefined} />
        <Stat
          label="Shubhali postlar ulushi"
          value={percent(n.qoidabuzarlik_ulushi)}
          note="reklama postlari ichida"
          emphasis={n.qoidabuzarlik_ulushi >= 0.5 ? 'border-qizil/40' : undefined}
        />
        <Stat label="Xavf balli" value={`${n.xavf_balli.toFixed(1)} / 3`} note="0 toza, 3 hammasi QIZIL" />
      </div>

      {/* Takroriy shoshirish: eng kuchli dalil */}
      {n.takroriy_shoshirish.length > 0 && (
        <section className="rounded-2xl border-2 border-sariq bg-sariq-bg p-5 sm:p-6">
          <div className="mb-4 flex items-center gap-2 text-sariq">
            <SeverityIcon severity="SARIQ" className="size-6" />
            <h2 className="text-lg font-bold text-slate-900">Takroriy shoshirish</h2>
            <span className="text-sm font-medium text-slate-700">· kuchli dalil</span>
          </div>
          <ul className="space-y-4">
            {n.takroriy_shoshirish.map((t) => (
              <li key={t.ibora} className="rounded-xl bg-white p-4">
                <div className="flex flex-wrap items-baseline gap-x-3">
                  <span className="text-xl font-bold">«{t.ibora}»</span>
                  <span className="font-semibold text-sariq">{t.kunlar_soni} xil kunda</span>
                </div>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {t.kunlar.map((k, i) => {
                    const h = t.postlar[i]
                    const cls = 'rounded-md border border-slate-200 bg-slate-50 px-2 py-0.5 font-mono text-xs'
                    return h ? (
                      <a key={k + i} href={h} target="_blank" rel="noreferrer noopener" className={`${cls} hover:border-slate-400`}>
                        {date(k)} ↗
                      </a>
                    ) : (
                      <span key={k + i} className={cls}>
                        {date(k)}
                      </span>
                    )
                  })}
                </div>
                <p className="mt-2 text-sm text-slate-600">{t.izoh}</p>
              </li>
            ))}
          </ul>
        </section>
      )}

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        {/* Darajalar taqsimoti */}
        <Card>
          <SectionTitle className="mb-4">Reklama postlari darajasi</SectionTitle>
          {severityTotal === 0 ? (
            <p className="text-sm text-slate-500">Reklama posti topilmadi.</p>
          ) : (
            <>
              <div className="flex h-6 gap-0.5 overflow-hidden rounded-md" role="img" aria-label="Darajalar taqsimoti">
                {SEVERITIES.filter((d) => n.daraja[d]).map((d) => (
                  <div
                    key={d}
                    title={`${d}: ${n.daraja[d]} ta (${percent((n.daraja[d] ?? 0) / severityTotal)})`}
                    style={{ width: `${((n.daraja[d] ?? 0) / severityTotal) * 100}%`, background: CHART_COLOR[d] }}
                  />
                ))}
              </div>
              <ul className="mt-4 space-y-2">
                {SEVERITIES.map((d) => (
                  <li key={d}>
                    <button
                      type="button"
                      onClick={() => {
                        setFilter(d)
                        listRef.current?.scrollIntoView({ behavior: 'smooth' })
                      }}
                      className="flex w-full items-center gap-3 rounded-lg px-2 py-1 text-sm hover:bg-slate-50"
                    >
                      <span className={SEVERITY_CLASS[d].text}>
                        <SeverityIcon severity={d} className="size-4" />
                      </span>
                      <span className="font-medium">{d}</span>
                      <span className="hidden truncate text-slate-500 sm:inline">{SEVERITY_TEXT[d].description}</span>
                      <span className="ml-auto font-semibold tabular-nums">{n.daraja[d] ?? 0}</span>
                      <span className="w-10 text-right text-slate-500 tabular-nums">{percent((n.daraja[d] ?? 0) / severityTotal)}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </>
          )}
        </Card>

        {/* Eng ko'p qoidalar */}
        <Card>
          <SectionTitle className="mb-4">Eng ko'p uchragan shubhalar</SectionTitle>
          {rules.length === 0 ? (
            <p className="text-sm text-slate-500">Shubha topilmadi.</p>
          ) : (
            <ul className="space-y-3">
              {rules.slice(0, 8).map(([id, count]) => (
                <li key={id} title={`${id}: ${count} ta post`}>
                  <div className="mb-1 flex justify-between gap-3 text-sm">
                    <span className="min-w-0 truncate text-slate-700">{ruleName(id)}</span>
                    <span className="font-semibold tabular-nums">{count}</span>
                  </div>
                  <div className="h-2 rounded-full bg-slate-100">
                    <div className="h-2 rounded-full bg-brand" style={{ width: `${(count / maxRule) * 100}%` }} />
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      {/* Eng og'ir postlar */}
      {n.eng_ogir.length > 0 && (
        <Card>
          <SectionTitle className="mb-3">Eng og'ir postlar</SectionTitle>
          <PostList posts={n.eng_ogir} ruleName={ruleName} />
        </Card>
      )}

      {/* Barcha postlar */}
      <div ref={listRef} className="scroll-mt-20">
        <Card>
          <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
            <SectionTitle>Barcha postlar · {posts.length}</SectionTitle>
            <div className="flex rounded-lg border border-slate-300 p-0.5 text-sm">
              {([null, ...SEVERITIES] as (Severity | null)[]).map((d) => (
                <button
                  key={d ?? 'hammasi'}
                  type="button"
                  onClick={() => setFilter(d)}
                  className={`rounded-md px-3 py-1 font-medium ${filter === d ? 'bg-slate-900 text-white' : 'text-slate-600 hover:bg-slate-100'}`}
                >
                  {d ?? 'Hammasi'}
                </button>
              ))}
            </div>
          </div>
          {posts.length === 0 ? (
            <p className="py-6 text-center text-sm text-slate-500">Bu darajada post yo'q.</p>
          ) : (
            <PostList posts={posts} ruleName={ruleName} />
          )}
        </Card>
      </div>
    </div>
  )
}

const CHART_COLOR: Record<Severity, string> = {
  QIZIL: 'var(--color-qizil)',
  SARIQ: 'var(--color-sariq-chart)',
  YASHIL: 'var(--color-yashil)',
}

function PostList({
  posts,
  ruleName,
}: {
  posts: { havola: string | null; sana: string; daraja: Severity; qoidalar: string[]; matn: string; reklama_ehtimoli?: string }[]
  ruleName: (id: string) => string
}) {
  return (
    <ul className="divide-y divide-slate-100">
      {posts.map((p, i) => (
        <li key={(p.havola ?? '') + i} className="flex gap-3 py-3">
          <div className="w-24 shrink-0 space-y-1">
            <SeverityBadge severity={p.daraja} />
            <div className="text-xs text-slate-500">{date(p.sana)}</div>
          </div>
          <div className="min-w-0 flex-1">
            <p className="line-clamp-3 text-sm whitespace-pre-line text-slate-800">{p.matn}</p>
            <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-500">
              {p.qoidalar.map((q) => (
                <span key={q} className="rounded bg-slate-100 px-1.5 py-0.5">
                  {ruleName(q)}
                </span>
              ))}
              {p.reklama_ehtimoli === 'reklama_emas' && <span>reklama emas</span>}
              {p.havola && (
                <a href={p.havola} target="_blank" rel="noreferrer noopener" className="font-medium text-brand hover:underline">
                  Postni ochish ↗
                </a>
              )}
            </div>
          </div>
        </li>
      ))}
    </ul>
  )
}
