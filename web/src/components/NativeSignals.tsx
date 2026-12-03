// Native integratsiya (so'zsiz reklama) belgilari: ✓/✗, dalil iqtibosi yoki kadr vaqti bilan; "Nima qilish kerak".
// Server: app/native_ad.py. Xulosa QIZIL yoki SARIQ emas, jarima ko'rsatilmaydi: avval to'lov fakti aniqlanadi.
import { duration } from '../lib/format'
import { NATIVE_TITLE } from '../lib/monitoring'
import type { NativeCheck } from '../lib/types'

const SOURCE: Record<string, string> = { kadr: 'kadr yozuvi', nutq: 'nutq', izoh: 'izoh', post: 'post', vision: "kadrda ko'rindi" }

export function NativeBadge({ className = '' }: { className?: string }) {
  return (
    <span className={`inline-flex items-center gap-1 rounded-md bg-purple-700 px-2 py-0.5 text-xs font-bold tracking-wide text-white ${className}`}>
      YASHIRIN REKLAMA EHTIMOLI
    </span>
  )
}

export function NativeSignals({ n, compact = false }: { n: NativeCheck; compact?: boolean }) {
  const likely = n.xulosa === 'yashirin_reklama_ehtimoli'
  return (
    <section className={`rounded-2xl border p-5 ${likely ? 'border-purple-300 bg-purple-50' : 'border-slate-200 bg-white'}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className={`font-semibold ${likely ? 'text-purple-900' : 'text-slate-800'}`}>
          {likely ? NATIVE_TITLE : 'Native integratsiya belgilari'}
        </h2>
        <span className="text-xs text-slate-500 tabular-nums">
          {n.soni}/{n.belgilar.length} belgi tasdiqlandi (chegara {n.chegara}) · {n.manba === 'llm' ? 'LLM + qoidalar' : 'qoidalar'}
        </span>
      </div>
      {(n.brend || n.mahsulot) && (
        <p className="mt-1 text-sm text-slate-600">
          {n.brend && (
            <>
              Brend: <b>{n.brend}</b>
            </>
          )}
          {n.mahsulot && <> · mahsulot: {n.mahsulot}</>}
        </p>
      )}
      <ul className="mt-3 space-y-2">
        {n.belgilar.map((s) => (
          <li key={s.kod} className="flex gap-2 text-sm">
            <span
              className={`mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-full text-xs font-bold ${
                s.bor ? 'bg-purple-700 text-white' : 'bg-slate-200 text-slate-500'
              }`}
              aria-label={s.bor ? 'bor' : "yo'q"}
            >
              {s.bor ? '✓' : '✗'}
            </span>
            <div className="min-w-0">
              <div className={s.bor ? 'font-medium text-slate-900' : 'text-slate-500'}>
                {s.kod}) {s.nomi}
              </div>
              {s.bor && !compact && (
                <ul className="mt-0.5 space-y-0.5 text-xs text-slate-600">
                  {s.dalil.slice(0, 4).map((d, i) => (
                    <li key={i} className="break-words">
                      <span className="font-mono text-slate-500">
                        {d.vaqt_s != null ? duration(d.vaqt_s) : SOURCE[d.manba] ?? d.manba}
                      </span>{' '}
                      {d.manba === 'post' ? (
                        <a href={d.iqtibos} target="_blank" rel="noreferrer" className="text-brand hover:underline">
                          boshqa post ↗
                        </a>
                      ) : (
                        <>
                          ({SOURCE[d.manba] ?? d.manba}): «{d.iqtibos}»
                        </>
                      )}
                    </li>
                  ))}
                </ul>
              )}
              {s.izoh && !compact && <div className="text-xs text-slate-400">{s.izoh}</div>}
            </div>
          </li>
        ))}
      </ul>
      {likely && n.nima_qilish && (
        <p className="mt-4 rounded-lg bg-white px-3 py-2 text-sm text-purple-900 ring-1 ring-purple-200">
          <b>Nima qilish kerak:</b> {n.nima_qilish}
        </p>
      )}
      {likely && (
        <p className="mt-2 text-xs text-slate-500">QIZIL yoki SARIQ emas, jarima ko'rsatilmaydi: avval to'lov fakti aniqlanadi.</p>
      )}
    </section>
  )
}
