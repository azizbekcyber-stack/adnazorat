// Benchmark: 4 rejim (LLM'siz, + lokal LLM, + Claude, faqat Claude) oltin to'plamda solishtiriladi.
import { Fragment, useEffect, useState } from 'react'
import { Card, PageHeader, SectionTitle, Stat, Chevron, Loading } from '../components/ui'
import { getBenchmark } from '../lib/api'
import { ReelsThroughput } from '../components/ReelsThroughput'
import { percent, time } from '../lib/format'
import type { Benchmark as BenchmarkT, BenchmarkMode } from '../lib/types'

const METRICS = [
  { k: 'qizil_f1', label: 'QIZIL F1', description: "Aniq taqiqlarni qanchalik to'g'ri topadi" },
  { k: 'modda_f1', label: 'Modda F1', description: "Buzilgan moddani to'g'ri ko'rsatadimi" },
  { k: 'daraja_aniqligi', label: 'Daraja aniqligi', description: "QIZIL, SARIQ, YASHIL to'g'ri qo'yilgan ulush" },
] as const

type Metric = (typeof METRICS)[number]['k']

/** Bir rejim bir necha model bilan o'lchanishi mumkin (masalan, ikki Ollama modeli): kalit rejim + model. */
const rowKey = (r: BenchmarkMode) => `${r.rejim}:${r.model ?? ''}`

function unfounded(r: BenchmarkMode): string {
  const a = r.asossiz_ayblov
  return a ? `${a.soni} / ${a.jami}` : '—'
}

const secs = (ms: number | null) => (ms === null ? '—' : ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`)

export function Benchmark() {
  const [b, setB] = useState<BenchmarkT | null>(null)
  const [sample, setSample] = useState(false)
  const [open, setOpen] = useState<string | null>(null)

  useEffect(() => {
    getBenchmark().then((r) => {
      setB(r.data)
      setSample(r.namuna)
    })
  }, [])

  if (!b) return <Loading />
  const primary = b.rejimlar.find((r) => r.rejim === 'none') ?? b.rejimlar[0]

  return (
    <div className="space-y-5">
      <PageHeader
        title="Benchmark"
        description={
          <>
            Oltin to'plam: {b.toplam}. Yangilangan: {time(b.yangilangan)}
            {sample && <span className="text-slate-500"> · namuna ma'lumot</span>}
          </>
        }
      />

      {/* Asosiy rejim raqamlari */}
      {primary && (
        <div>
          <h2 className="mb-2 text-sm font-semibold text-slate-600">
            Asosiy rejim: {primary.nomi}
            <span className="font-normal text-slate-500"> · qoidalar va o'zimiz o'qitgan model</span>
          </h2>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat label="QIZIL F1" value={percent(primary.qizil_f1)} />
            <Stat label="Daraja aniqligi" value={percent(primary.daraja_aniqligi)} />
            <Stat
              label="Asossiz ayblovlar"
              value={unfounded(primary)}
              note={
                primary.asossiz_ayblov
                  ? `${percent(primary.asossiz_ayblov.ulushi, 1)} · QIZIL hukmlar ichida ${percent(primary.asossiz_ayblov.qizil_ichida_ulushi)}`
                  : 'QIZIL dedi, aslida QIZIL emas'
              }
              emphasis="border-brand/40 bg-brand-bg"
            />
            <Stat label="Bitta reklamaga" value={secs(primary.vaqt_ms)} note={primary.chetga_chiqadi ? 'chetga chiqadi' : "ma'lumot chetga chiqmaydi"} />
          </div>
        </div>
      )}

      {/* Har bir metrika: rejimlar bo'yicha alohida kichik grafik */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
        {METRICS.map((m) => (
          <Card key={m.k}>
            <SectionTitle>{m.label}</SectionTitle>
            <p className="mb-4 text-xs text-slate-500">{m.description}</p>
            <ul className="space-y-3">
              {b.rejimlar.map((r) => (
                <MetricRow key={rowKey(r)} r={r} k={m.k} top1={r.rejim === 'none'} />
              ))}
            </ul>
          </Card>
        ))}
      </div>

      {/* To'liq jadval */}
      <Card className="overflow-x-auto p-0! sm:p-0!">
        <table className="w-full min-w-[760px] text-sm">
          <thead className="border-b border-slate-200 bg-slate-50 text-left text-xs font-semibold tracking-wide text-slate-500 uppercase">
            <tr>
              <th className="px-4 py-3">Rejim</th>
              <th className="px-3 py-3 text-right">QIZIL F1</th>
              <th className="px-3 py-3 text-right">Modda F1</th>
              <th className="px-3 py-3 text-right">Daraja</th>
              <th className="bg-brand-bg px-3 py-3 text-right text-brand">Asossiz ayblov</th>
              <th className="px-3 py-3 text-right">To'qima modda</th>
              <th className="px-3 py-3 text-right">Vaqt</th>
              <th className="px-3 py-3 text-right">1000 ta, $</th>
              <th className="px-4 py-3">Ma'lumot</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {b.rejimlar.map((r) => {
              const pending = r.holat === 'kutilmoqda'
              const collections = Object.entries(r.toplamlar ?? {})
              return (
                <Fragment key={rowKey(r)}>
                  <tr className={pending ? 'text-slate-400' : ''}>
                    <td className="px-4 py-3">
                      <button
                        type="button"
                        disabled={collections.length === 0}
                        onClick={() => setOpen(open === rowKey(r) ? null : rowKey(r))}
                        className="text-left disabled:cursor-default"
                      >
                        <span className="font-semibold text-slate-900">
                          {collections.length > 0 && (
                            <Chevron className={`mr-1 inline size-3.5 align-[-2px] ${open === rowKey(r) ? '' : '-rotate-90'}`} />
                          )}
                          {r.nomi}
                        </span>
                        <span className="block text-xs text-slate-500">{pending ? 'kalit kutilmoqda' : (r.model ?? 'qoidalar + model')}</span>
                      </button>
                    </td>
                    <NumCell v={percent(r.qizil_f1)} />
                    <NumCell v={percent(r.modda_f1)} />
                    <NumCell v={percent(r.daraja_aniqligi)} />
                    <td className="bg-brand-bg/60 px-3 py-3 text-right font-bold tabular-nums">{unfounded(r)}</td>
                    <NumCell v={r.toqima_modda ?? '—'} warn={(r.toqima_modda ?? 0) > 0} />
                    <NumCell v={secs(r.vaqt_ms)} />
                    <NumCell v={r.narx_1000_usd === null ? '—' : `$${r.narx_1000_usd.toFixed(2)}`} />
                    <td className="px-4 py-3 text-xs">
                      {r.chetga_chiqadi ? (
                        <span className="rounded bg-slate-100 px-1.5 py-0.5 text-slate-600">chet el serveriga</span>
                      ) : (
                        <span className="rounded bg-yashil-bg px-1.5 py-0.5 text-yashil">lokal</span>
                      )}
                    </td>
                  </tr>
                  {open === rowKey(r) &&
                    collections.map(([name, t]) => {
                      const x = t as Record<string, number | null>
                      return (
                        <tr key={`${rowKey(r)}-${name}`} className="bg-slate-50 text-xs text-slate-600">
                          <td className="px-4 py-2 pl-9">
                            {name === 'C' ? 'C: Telegram postlari' : name === 'B' ? "B: ko'cha bannerlari" : name} · {x.n} ta
                          </td>
                          <NumCell v={percent(x.qizil_f1)} />
                          <NumCell v={percent(x.modda_f1)} />
                          <NumCell v={percent(x.daraja_aniqligi)} />
                          <td className="bg-brand-bg/40 px-3 py-2" />
                          <NumCell v={x.toqima_modda ?? '—'} />
                          <NumCell v={secs(x.vaqt_ms ?? null)} />
                          <td colSpan={2} className="px-4 py-2">
                            {x.belgilandi_f1 !== undefined && `buzilishni ajratish F1: ${percent(x.belgilandi_f1)}`}
                          </td>
                        </tr>
                      )
                    })}
                </Fragment>
              )
            })}
          </tbody>
        </table>
      </Card>

      <ReelsThroughput />

      <p className="text-xs leading-relaxed text-slate-500">
        <b>Asossiz ayblov:</b> tizim QIZIL degan, oltin belgi esa SARIQ yoki YASHIL. SARIQ ayblov emas ("tekshiring"),
        shuning uchun sanalmaydi. <b>To'qima modda:</b> LLM o'ylab topgan modda yoki iqtibos, qo'riqchi ularni ushlaydi.
        F1 va aniqlik 0 dan 100% gacha, ko'pi yaxshi.
      </p>
    </div>
  )
}

function MetricRow({ r, k, top1 }: { r: BenchmarkMode; k: Metric; top1: boolean }) {
  const v = r[k]
  return (
    <li title={`${r.nomi}: ${v === null ? 'kalit kutilmoqda' : percent(v, 1)}`}>
      <div className="mb-1 flex justify-between gap-2 text-sm">
        <span className={top1 ? 'font-semibold' : 'text-slate-700'}>{r.nomi}</span>
        <span className="font-semibold tabular-nums">{v === null ? <span className="font-normal text-slate-400">kalit kutilmoqda</span> : percent(v)}</span>
      </div>
      <div className="h-2.5 rounded-full bg-slate-100">
        {v !== null && <div className="h-2.5 rounded-full bg-brand" style={{ width: `${Math.max(1, v * 100)}%`, opacity: top1 ? 1 : 0.55 }} />}
      </div>
    </li>
  )
}

function NumCell({ v, warn }: { v: string | number; warn?: boolean }) {
  return <td className={`px-3 py-3 text-right tabular-nums ${warn ? 'font-semibold text-qizil' : ''}`}>{v}</td>
}
