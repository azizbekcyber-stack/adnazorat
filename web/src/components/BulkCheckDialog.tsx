// Ommaviy tekshiruv oynasi: rejim (5 / 10 / 100 / Hammasi / Sana oralig'i), har manba va jami bo'yicha postlar, vaqt,
// narx; "Hammasi" yoki jami 100 dan ko'p bo'lsa aniq raqamlar bilan tasdiq. Boshlangach Tekshiruv sahifasi ochiladi.
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router'
import { estimateBulk, startBulk, type BulkEstimate, type BulkMode } from '../lib/bulkCheck'
import { PlatformIcon } from './Platform'
import { Button, INPUT, Spinner } from './ui'

type Choice = '5' | '10' | '100' | 'hammasi' | 'oraliq'

const minutes = (s: number) => (s < 60 ? `${Math.max(1, Math.round(s))} s` : s < 3600 ? `~${Math.round(s / 60)} daqiqa` : `~${(s / 3600).toFixed(1)} soat`)

export function BulkCheckDialog({ ids, onClose }: { ids: string[]; onClose: () => void }) {
  const navigate = useNavigate()
  const [choice, setChoice] = useState<Choice>('10')
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [est, setEst] = useState<BulkEstimate | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [confirming, setConfirming] = useState(false)
  const [starting, setStarting] = useState(false)

  const mode: BulkMode | null =
    choice === 'hammasi'
      ? { rejim: 'hammasi' }
      : choice === 'oraliq'
        ? from && to
          ? { rejim: 'oraliq', dan: from, gacha: to }
          : null
        : { rejim: 'n', n: Number(choice) as 5 | 10 | 100 }
  const modeKey = JSON.stringify(mode)

  useEffect(() => {
    if (!mode) return
    let cancelled = false
    setLoading(true) // eslint-disable-line react-hooks/set-state-in-effect
    setError(null)
    estimateBulk(ids, mode)
      .then((e) => !cancelled && setEst(e))
      .catch((e) => !cancelled && (setEst(null), setError(e instanceof Error ? e.message : String(e))))
      .finally(() => !cancelled && setLoading(false))
    return () => {
      cancelled = true
    }
  }, [modeKey]) // eslint-disable-line react-hooks/exhaustive-deps

  async function start() {
    if (!mode || !est) return
    if (est.tasdiq_kerak && !confirming) return setConfirming(true)
    setStarting(true)
    setError(null)
    try {
      const job = await startBulk(ids, mode)
      navigate(`/tekshiruv/${job.id}`)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
      setStarting(false)
      setConfirming(false)
    }
  }

  return (
    <div className="fixed inset-0 z-40 flex items-end justify-center bg-slate-900/40 p-0 sm:items-center sm:p-4" role="dialog" aria-modal="true">
      <div className="max-h-[92vh] w-full max-w-3xl overflow-y-auto rounded-t-2xl bg-white p-5 shadow-xl sm:rounded-2xl sm:p-6">
        <div className="flex items-start justify-between gap-3">
          <div>
            <h2 className="text-lg font-bold">Ommaviy tekshiruv: {ids.length} ta manba</h2>
            <p className="text-sm text-slate-500">
              Postlar kuzatuvchi yo'lidan o'tadi; topilmalar bildirishnoma navbatiga tushadi. Avval ko'rilgan postlar qayta tahlil qilinmaydi.
            </p>
          </div>
          <button type="button" onClick={onClose} className="rounded-lg px-2 py-1 text-slate-500 hover:bg-slate-100" aria-label="Yopish">
            ✕
          </button>
        </div>

        {confirming && est ? (
          <div className="mt-5 space-y-4">
            <div className="rounded-xl border border-amber-300 bg-amber-50 p-4 text-sm text-amber-900">
              <p className="font-semibold">Katta tekshiruv. Tasdiqlaysizmi?</p>
              <ul className="mt-2 list-disc space-y-0.5 pl-5">
                <li>
                  {est.manbalar.length} ta manba, jami <b>{est.jami.postlar}</b> ta post
                  {est.jami.avval_korilgan > 0 && ` (avval ko'rilgan ~${est.jami.avval_korilgan} tasi qayta tahlil qilinmaydi)`}
                </li>
                <li>
                  Taxminiy vaqt: <b>{minutes(est.jami.vaqt_s)}</b>
                </li>
                <li>
                  Taxminiy narx: <b>${est.jami.narx_usd.toFixed(2)}</b>
                </li>
              </ul>
            </div>
            <div className="flex flex-wrap justify-end gap-2">
              <Button variant="ikkinchi" onClick={() => setConfirming(false)}>
                Orqaga
              </Button>
              <Button onClick={start} loading={starting}>
                Ha, {est.jami.postlar} ta postni tekshirish
              </Button>
            </div>
          </div>
        ) : (
          <div className="mt-5 space-y-4">
            <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Postlar">
              {(
                [
                  ['5', 'Oxirgi 5'],
                  ['10', 'Oxirgi 10'],
                  ['100', 'Oxirgi 100'],
                  ['hammasi', 'Hammasi'],
                  ['oraliq', "Sana oralig'i"],
                ] as const
              ).map(([k, label]) => (
                <button
                  key={k}
                  type="button"
                  onClick={() => setChoice(k)}
                  aria-pressed={choice === k}
                  className={`rounded-lg border px-3.5 py-2 text-sm font-semibold transition ${
                    choice === k ? 'border-brand bg-brand-bg text-brand' : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
            {choice === 'oraliq' && (
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <input type="date" value={from} onChange={(e) => setFrom(e.target.value)} className={`${INPUT} w-auto!`} aria-label="Sanadan" />
                <span className="text-slate-500">–</span>
                <input type="date" value={to} onChange={(e) => setTo(e.target.value)} className={`${INPUT} w-auto!`} aria-label="Sanagacha" />
              </div>
            )}

            {loading && (
              <div className="flex items-center gap-2 text-sm text-slate-500">
                <Spinner className="size-4" /> Postlar soni hisoblanmoqda…
              </div>
            )}
            {!loading && est && mode && (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead className="text-xs tracking-wide text-slate-500 uppercase">
                    <tr className="border-b border-slate-200">
                      <th className="py-2 pr-3 font-semibold">Manba</th>
                      <th className="py-2 pr-3 text-right font-semibold">Jami</th>
                      <th className="py-2 pr-3 text-right font-semibold">Tekshiriladi</th>
                      <th className="py-2 pr-3 text-right font-semibold">Vaqt</th>
                      <th className="py-2 text-right font-semibold">Narx</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {est.manbalar.map((r) => (
                      <tr key={r.id}>
                        <td className="py-2 pr-3">
                          <div className="flex items-center gap-2">
                            <PlatformIcon platform={r.platforma} className="size-4 shrink-0 text-slate-500" />
                            <span className="font-medium text-slate-900">{r.nomi}</span>
                          </div>
                          {r.izoh && <div className="text-xs text-amber-700">{r.izoh}</div>}
                          {r.avval_korilgan > 0 && <div className="text-xs text-slate-500">avval ko'rilgan: {r.avval_korilgan}</div>}
                        </td>
                        <td className="py-2 pr-3 text-right tabular-nums text-slate-600">
                          {r.jami_media ?? '—'}
                          {r.taxmin && r.jami_media !== null && <span title="taxmin">~</span>}
                        </td>
                        <td className="py-2 pr-3 text-right font-semibold tabular-nums">{r.postlar ?? '—'}</td>
                        <td className="py-2 pr-3 text-right tabular-nums text-slate-600">{minutes(r.vaqt_s)}</td>
                        <td className="py-2 text-right tabular-nums text-slate-600">${r.narx_usd.toFixed(3)}</td>
                      </tr>
                    ))}
                    <tr className="font-semibold">
                      <td className="py-2 pr-3">Jami</td>
                      <td />
                      <td className="py-2 pr-3 text-right tabular-nums">{est.jami.postlar}</td>
                      <td className="py-2 pr-3 text-right tabular-nums">{minutes(est.jami.vaqt_s)}</td>
                      <td className="py-2 text-right tabular-nums">${est.jami.narx_usd.toFixed(2)}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            )}
            {error && <div className="rounded-lg bg-qizil-bg px-3 py-2 text-sm text-qizil">{error}</div>}
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs text-slate-500">Sahifa yopilsa ham tekshiruv davom etadi. Natija Tarix'da.</span>
              <div className="flex gap-2">
                <Button variant="ikkinchi" onClick={onClose}>
                  Bekor qilish
                </Button>
                <Button onClick={start} disabled={!mode || !est || loading} loading={starting}>
                  Tekshirishni boshlash
                </Button>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
