// Benchmark: 4 rejim (LLM'siz, + lokal LLM, + Claude, faqat Claude) oltin to'plamda solishtiriladi.
import { Fragment, useEffect, useState } from 'react'
import { Card, SahifaSarlavha, Sarlavha, Stat, Strelka, Yuklanmoqda } from '../components/ui'
import { benchmarkOl } from '../lib/api'
import { foiz, vaqt } from '../lib/format'
import type { Benchmark as BenchmarkT, BenchmarkRejim } from '../lib/types'

const METRIKALAR = [
  { k: 'qizil_f1', nomi: 'QIZIL F1', tavsif: "Aniq taqiqlarni qanchalik to'g'ri topadi" },
  { k: 'modda_f1', nomi: 'Modda F1', tavsif: "Buzilgan moddani to'g'ri ko'rsatadimi" },
  { k: 'daraja_aniqligi', nomi: 'Daraja aniqligi', tavsif: "QIZIL, SARIQ, YASHIL to'g'ri qo'yilgan ulush" },
] as const

type Metrika = (typeof METRIKALAR)[number]['k']

function asossiz(r: BenchmarkRejim): string {
  const a = r.asossiz_ayblov
  return a ? `${a.soni} / ${a.jami}` : '—'
}

const sekund = (ms: number | null) => (ms === null ? '—' : ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`)

export function Benchmark() {
  const [b, setB] = useState<BenchmarkT | null>(null)
  const [namuna, setNamuna] = useState(false)
  const [ochiq, setOchiq] = useState<string | null>(null)

  useEffect(() => {
    benchmarkOl().then((r) => {
      setB(r.data)
      setNamuna(r.namuna)
    })
  }, [])

  if (!b) return <Yuklanmoqda />
  const asosiy = b.rejimlar.find((r) => r.rejim === 'none') ?? b.rejimlar[0]

  return (
    <div className="space-y-5">
      <SahifaSarlavha
        title="Benchmark"
        tavsif={
          <>
            Oltin to'plam: {b.toplam}. Yangilangan: {vaqt(b.yangilangan)}
            {namuna && <span className="text-slate-500"> · namuna ma'lumot</span>}
          </>
        }
      />

      {/* Asosiy rejim raqamlari */}
      {asosiy && (
        <div>
          <h2 className="mb-2 text-sm font-semibold text-slate-600">
            Asosiy rejim: {asosiy.nomi}
            <span className="font-normal text-slate-500"> · qoidalar va o'zimiz o'qitgan model</span>
          </h2>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat label="QIZIL F1" qiymat={foiz(asosiy.qizil_f1)} />
            <Stat label="Daraja aniqligi" qiymat={foiz(asosiy.daraja_aniqligi)} />
            <Stat
              label="Asossiz ayblovlar"
              qiymat={asossiz(asosiy)}
              izoh={
                asosiy.asossiz_ayblov
                  ? `${foiz(asosiy.asossiz_ayblov.ulushi, 1)} · QIZIL hukmlar ichida ${foiz(asosiy.asossiz_ayblov.qizil_ichida_ulushi)}`
                  : 'QIZIL dedi, aslida QIZIL emas'
              }
              urg="border-brand/40 bg-brand-bg"
            />
            <Stat label="Bitta reklamaga" qiymat={sekund(asosiy.vaqt_ms)} izoh={asosiy.chetga_chiqadi ? 'chetga chiqadi' : "ma'lumot chetga chiqmaydi"} />
          </div>
        </div>
      )}

      {/* Har bir metrika: rejimlar bo'yicha alohida kichik grafik */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
        {METRIKALAR.map((m) => (
          <Card key={m.k}>
            <Sarlavha>{m.nomi}</Sarlavha>
            <p className="mb-4 text-xs text-slate-500">{m.tavsif}</p>
            <ul className="space-y-3">
              {b.rejimlar.map((r) => (
                <MetrikaQator key={r.rejim} r={r} k={m.k} eng={r.rejim === 'none'} />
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
              const kut = r.holat === 'kutilmoqda'
              const toplamlar = Object.entries(r.toplamlar ?? {})
              return (
                <Fragment key={r.rejim}>
                  <tr className={kut ? 'text-slate-400' : ''}>
                    <td className="px-4 py-3">
                      <button
                        type="button"
                        disabled={toplamlar.length === 0}
                        onClick={() => setOchiq(ochiq === r.rejim ? null : r.rejim)}
                        className="text-left disabled:cursor-default"
                      >
                        <span className="font-semibold text-slate-900">
                          {toplamlar.length > 0 && (
                            <Strelka className={`mr-1 inline size-3.5 align-[-2px] ${ochiq === r.rejim ? '' : '-rotate-90'}`} />
                          )}
                          {r.nomi}
                        </span>
                        <span className="block text-xs text-slate-500">{kut ? 'kalit kutilmoqda' : (r.model ?? 'qoidalar + model')}</span>
                      </button>
                    </td>
                    <Raqam v={foiz(r.qizil_f1)} />
                    <Raqam v={foiz(r.modda_f1)} />
                    <Raqam v={foiz(r.daraja_aniqligi)} />
                    <td className="bg-brand-bg/60 px-3 py-3 text-right font-bold tabular-nums">{asossiz(r)}</td>
                    <Raqam v={r.toqima_modda ?? '—'} ogoh={(r.toqima_modda ?? 0) > 0} />
                    <Raqam v={sekund(r.vaqt_ms)} />
                    <Raqam v={r.narx_1000_usd === null ? '—' : `$${r.narx_1000_usd.toFixed(2)}`} />
                    <td className="px-4 py-3 text-xs">
                      {r.chetga_chiqadi ? (
                        <span className="rounded bg-slate-100 px-1.5 py-0.5 text-slate-600">chet el serveriga</span>
                      ) : (
                        <span className="rounded bg-yashil-bg px-1.5 py-0.5 text-yashil">lokal</span>
                      )}
                    </td>
                  </tr>
                  {ochiq === r.rejim &&
                    toplamlar.map(([nom, t]) => {
                      const x = t as Record<string, number | null>
                      return (
                        <tr key={nom} className="bg-slate-50 text-xs text-slate-600">
                          <td className="px-4 py-2 pl-9">
                            {nom === 'C' ? 'C: Telegram postlari' : nom === 'B' ? "B: ko'cha bannerlari" : nom} · {x.n} ta
                          </td>
                          <Raqam v={foiz(x.qizil_f1)} />
                          <Raqam v={foiz(x.modda_f1)} />
                          <Raqam v={foiz(x.daraja_aniqligi)} />
                          <td className="bg-brand-bg/40 px-3 py-2" />
                          <Raqam v={x.toqima_modda ?? '—'} />
                          <Raqam v={sekund(x.vaqt_ms ?? null)} />
                          <td colSpan={2} className="px-4 py-2">
                            {x.belgilandi_f1 !== undefined && `buzilishni ajratish F1: ${foiz(x.belgilandi_f1)}`}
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

      <p className="text-xs leading-relaxed text-slate-500">
        <b>Asossiz ayblov:</b> tizim QIZIL degan, oltin belgi esa SARIQ yoki YASHIL. SARIQ ayblov emas ("tekshiring"),
        shuning uchun sanalmaydi. <b>To'qima modda:</b> LLM o'ylab topgan modda yoki iqtibos, qo'riqchi ularni ushlaydi.
        F1 va aniqlik 0 dan 100% gacha, ko'pi yaxshi.
      </p>
    </div>
  )
}

function MetrikaQator({ r, k, eng }: { r: BenchmarkRejim; k: Metrika; eng: boolean }) {
  const v = r[k]
  return (
    <li title={`${r.nomi}: ${v === null ? 'kalit kutilmoqda' : foiz(v, 1)}`}>
      <div className="mb-1 flex justify-between gap-2 text-sm">
        <span className={eng ? 'font-semibold' : 'text-slate-700'}>{r.nomi}</span>
        <span className="font-semibold tabular-nums">{v === null ? <span className="font-normal text-slate-400">kalit kutilmoqda</span> : foiz(v)}</span>
      </div>
      <div className="h-2.5 rounded-full bg-slate-100">
        {v !== null && <div className="h-2.5 rounded-full bg-brand" style={{ width: `${Math.max(1, v * 100)}%`, opacity: eng ? 1 : 0.55 }} />}
      </div>
    </li>
  )
}

function Raqam({ v, ogoh }: { v: string | number; ogoh?: boolean }) {
  return <td className={`px-3 py-3 text-right tabular-nums ${ogoh ? 'font-semibold text-qizil' : ''}`}>{v}</td>
}
