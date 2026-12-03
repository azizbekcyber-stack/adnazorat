// Ommaviy tekshiruv: jarayon jonli (manba bo'yicha "alifshop.uz: 34/120"), "To'xtatish" (ishlanayotgan post tugagach),
// tugagach manbalar bo'yicha jadval (tekshirildi / reklama / noaniq / oddiy / QIZIL / SARIQ / xato / avval ko'rilgan)
// va umumiy PDF. Topilmalar bildirishnoma navbatida ("Ommaviy tekshiruv #id" belgisi bilan).
import { useState } from 'react'
import { Link } from 'react-router'
import { modeLabel, stopCheck, type BulkCounts } from '../lib/bulkCheck'
import { relativeTime } from '../lib/format'
import { linkCheckPdf, type LinkCheck } from '../lib/linkCheck'
import { PlatformIcon } from './Platform'
import { Button, Card, SectionTitle } from './ui'
import { SourceResult } from './SourceResult'
import { PLATFORM } from '../lib/monitoring'

const COLS: [keyof BulkCounts, string][] = [
  ['tekshirildi', 'Tekshirildi'],
  ['reklama', 'Reklama'],
  ['noaniq', 'Noaniq'],
  ['oddiy', 'Oddiy'],
  ['QIZIL', 'QIZIL'],
  ['SARIQ', 'SARIQ'],
  ['bildirishnoma', 'Bildirishnoma'],
  ['xato', 'Xato'],
  ['avval_korilgan', "Avval ko'rilgan"],
  ['natijasiz', 'Natijasiz'],
]

const STATE: Record<string, string> = {
  navbatda: 'navbatda',
  'postlar olinmoqda': 'postlar olinmoqda…',
  ishlamoqda: 'tekshirilmoqda',
  tayyor: 'tayyor',
  xato: 'xato',
  toxtatildi: "to'xtatildi",
}

export function BulkView({ c }: { c: LinkCheck }) {
  const running = c.holat === 'kutilmoqda' || c.holat === 'ishlamoqda'
  const [stopping, setStopping] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const sources = c.manbalar ?? []
  const [tab, setTab] = useState(0)
  const listed = sources.filter((s) => s.postlar)
  const current = listed[Math.min(tab, listed.length - 1)]

  async function stop() {
    setStopping(true)
    setError(null)
    try {
      await stopCheck(c.id)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
      setStopping(false)
    }
  }

  return (
    <>
      <Card>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h1 className="text-xl font-bold">
              Ommaviy tekshiruv #{c.id}
              {!running && c.toxtatildi && <span className="ml-2 text-sm font-semibold text-amber-700">to'xtatildi</span>}
            </h1>
            <p className="mt-1 text-sm text-slate-500">
              {sources.length} ta manba · {modeLabel(c.rejim)}
              {c.kim && ` · ${c.kim}`}
              {c.tugagan ? ` · ${relativeTime(c.tugagan)}` : c.boshlangan ? ` · boshlandi ${relativeTime(c.boshlangan)}` : ''}
              {c.vaqt_s !== undefined && ` · ${Math.round(c.vaqt_s)} s`}
            </p>
          </div>
          {running ? (
            <Button variant="ikkinchi" onClick={stop} loading={stopping || c.toxtatilmoqda} disabled={c.toxtatilmoqda}>
              {c.toxtatilmoqda ? "To'xtatilmoqda…" : "To'xtatish"}
            </Button>
          ) : (
            <div className="flex flex-wrap gap-2">
              <Link to="/kuzatuv" className="rounded-lg border border-slate-300 bg-white px-4 py-2.5 text-sm font-semibold hover:bg-slate-50">
                Bildirishnomalar
              </Link>
              <a href={linkCheckPdf(c.id)} className="rounded-lg border border-slate-300 bg-white px-4 py-2.5 text-sm font-semibold hover:bg-slate-50">
                PDF yuklab olish
              </a>
            </div>
          )}
        </div>
        {running && <p className="mt-3 text-sm font-medium text-slate-800">{c.bosqich}</p>}
        {error && <p className="mt-2 text-sm text-qizil">{error}</p>}
      </Card>

      <Card className="p-0! sm:p-0!">
        <div className="border-b border-slate-100 px-5 py-4">
          <SectionTitle>Manbalar</SectionTitle>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs tracking-wide text-slate-500 uppercase">
              <tr className="border-b border-slate-200">
                <th className="px-5 py-2 font-semibold">Manba</th>
                <th className="py-2 pr-3 font-semibold">Jarayon</th>
                {COLS.map(([k, label]) => (
                  <th key={k} className="py-2 pr-3 text-right font-semibold">
                    {label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {sources.map((s) => (
                <tr key={s.id} className="align-top">
                  <td className="px-5 py-2.5">
                    <div className="flex items-center gap-2">
                      <PlatformIcon platform={s.platforma} className="size-4 shrink-0 text-slate-500" />
                      <span className="font-medium text-slate-900">{s.nomi}</span>
                    </div>
                    {(s.xato || s.izoh) && <div className={`mt-0.5 text-xs ${s.xato ? 'text-qizil' : 'text-amber-700'}`}>{s.xato ?? s.izoh}</div>}
                    {!!s.sanoqlar.noaniq_sariq_qizil && (
                      <div className="mt-0.5 text-xs text-slate-500">
                        {s.sanoqlar.noaniq_sariq_qizil} ta noaniq tasnifli post tahlilda SARIQ/QIZIL — inspektor ko'rsin
                        (bildirishnoma yaratilmaydi)
                      </div>
                    )}
                  </td>
                  <td className="py-2.5 pr-3 whitespace-nowrap">
                    <div className="text-slate-700 tabular-nums">
                      {s.manba}: {s.tayyor}/{s.jami}
                    </div>
                    <div className="text-xs text-slate-500">{STATE[s.holat] ?? s.holat}</div>
                    {s.jami > 0 && (
                      <div className="mt-1 h-1.5 w-28 rounded-full bg-slate-100">
                        <div className="h-1.5 rounded-full bg-brand" style={{ width: `${Math.round((s.tayyor / s.jami) * 100)}%` }} />
                      </div>
                    )}
                  </td>
                  {COLS.map(([k]) => (
                    <td
                      key={k}
                      className={`py-2.5 pr-3 text-right tabular-nums ${
                        k === 'QIZIL' && s.sanoqlar[k] ? 'font-bold text-qizil' : k === 'SARIQ' && s.sanoqlar[k] ? 'font-bold text-sariq' : 'text-slate-700'
                      }`}
                    >
                      {s.sanoqlar[k] ?? 0}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      {listed.length > 1 && (
        <div role="tablist" aria-label="Manbalar" className="flex flex-wrap gap-2">
          {listed.map((s, i) => (
            <button
              key={s.id}
              type="button"
              role="tab"
              aria-selected={s === current}
              onClick={() => setTab(i)}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-sm font-medium ${
                s === current ? 'border-brand bg-brand-bg text-brand' : 'border-slate-200 bg-white text-slate-600 hover:border-slate-300'
              }`}
            >
              <PlatformIcon platform={s.platforma} className="size-4" />
              {s.nomi}
              {!!(s.sanoqlar.QIZIL + s.sanoqlar.SARIQ) && (
                <span className="rounded bg-slate-900 px-1.5 text-xs text-white tabular-nums">{s.sanoqlar.QIZIL + s.sanoqlar.SARIQ}</span>
              )}
            </button>
          ))}
        </div>
      )}
      {current && (
        <SourceResult
          key={current.id}
          platform={current.platforma}
          title={current.nomi}
          subtitle={
            <>
              @{current.manba} · {PLATFORM[current.platforma]} · {current.tayyor}/{current.jami} post
              {!!current.sanoqlar.bildirishnoma && ` · ${current.sanoqlar.bildirishnoma} ta bildirishnoma`}
            </>
          }
          counts={current.sanoqlar}
          rows={current.postlar ?? []}
        />
      )}
      {c.qayta_tiklandi && <p className="text-xs text-slate-500">{c.qayta_tiklandi}.</p>}

      {!!c.log?.length && (
        <details className="rounded-xl border border-slate-200 bg-white px-4 py-3 text-xs text-slate-600">
          <summary className="cursor-pointer font-semibold text-slate-700">Jurnal ({c.log.length})</summary>
          <ul className="mt-2 space-y-1">
            {c.log.map((l, i) => (
              <li key={i}>{l}</li>
            ))}
          </ul>
        </details>
      )}
      <p className="text-xs text-slate-500">
        Topilmalar bildirishnoma navbatida «Ommaviy tekshiruv #{c.id}» belgisi bilan. Avval tahlil qilingan postlar qayta tahlil
        qilinmadi: saqlangan natijasi ko'rsatiladi va barcha sanoqlarga kiradi. Sahifa yopilsa ham tekshiruv davom etadi.
      </p>
    </>
  )
}
