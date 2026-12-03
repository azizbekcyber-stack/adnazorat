import { useState } from 'react'
import { SEVERITY_CLASS } from '../lib/severity'
import { duration, fineBhm, fineSom, date } from '../lib/format'
import type { Review, Decision, Finding } from '../lib/types'
import { frameTimes } from '../lib/video'
import { SeverityBadge } from './SeverityBadge'
import { QuoteBlock, Quotes } from './Quotes'
import { Chevron } from './ui'

interface Props {
  finding: Finding
  decision: Review | undefined
  selected: boolean
  select: () => void
  decide: (decision: Decision, note?: string) => Promise<void>
}

export function FindingCard({ finding: t, decision, selected, select, decide }: Props) {
  const k = SEVERITY_CLASS[t.daraja]
  const [sending, setSending] = useState<Decision | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [note, setNote] = useState('')

  async function onDown(q: Decision) {
    setSending(q)
    setError(null)
    try {
      await decide(q, note.trim() || undefined)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setSending(null)
    }
  }

  return (
    <article
      id={`topilma-${t.id}`}
      onClick={select}
      className={`scroll-mt-24 rounded-xl border border-l-8 bg-white shadow-sm transition ${k.border} ${
        selected ? 'ring-2 ring-slate-900/50' : ''
      }`}
    >
      {/* Sarlavha */}
      <header className="flex flex-wrap items-start gap-x-3 gap-y-2 border-b border-slate-100 px-5 py-4">
        <span className="mt-0.5 rounded bg-slate-100 px-1.5 py-0.5 font-mono text-xs text-slate-500">{t.id}</span>
        <h3 className="min-w-0 flex-1 text-lg leading-snug font-semibold">{t.nomi}</h3>
        <SeverityBadge severity={t.daraja} />
        <div className="w-full text-sm text-slate-500">
          {t.moddalar.map((m) => `${m}-modda`).join(', ')}
          {decision && (
            <span
              className={`ml-3 rounded px-2 py-0.5 text-xs font-semibold ${
                decision.qaror === 'tasdiqlash' ? 'bg-slate-900 text-white' : 'bg-slate-200 text-slate-700 line-through'
              }`}
            >
              {decision.qaror === 'tasdiqlash' ? 'Inspektor tasdiqladi' : 'Inspektor rad etdi'}
            </span>
          )}
        </div>
      </header>

      <div className="space-y-4 px-5 py-4">
        {/* Reklamadagi joy yoki yetishmaydigan narsa */}
        {t.tur === 'match' && t.parchalar.length > 0 && (
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span className="text-slate-500">Reklamada:</span>
            {t.parchalar.map((p, i) => (
              <mark key={i} className={`rounded px-1.5 py-0.5 ${k.mark} text-slate-900`}>
                {p.matn}
              </mark>
            ))}
          </div>
        )}
        {frameTimes(t).length > 0 && (
          <div className="text-sm text-slate-600">
            <span className="text-slate-500">Videoda:</span>{' '}
            <span className="font-mono">{frameTimes(t).map(duration).join(', ')}</span>
          </div>
        )}
        {t.tur === 'missing' && (
          <div className={`rounded-lg px-3 py-2 text-sm ${k.bg}`}>
            <span className="font-semibold">Yetishmaydi:</span> {t.yetishmaydi.join(', ')}
            {t.dalil.length > 0 && (
              <span className="text-slate-600"> · qoida nega qo'llandi: {t.dalil.map((d) => `«${d.matn}»`).join(', ')}</span>
            )}
          </div>
        )}

        <Quotes quotes={t.iqtiboslar} />

        {t.izoh && <p className="leading-relaxed text-slate-700">{t.izoh}</p>}

        {/* Inspektorga savol: demo'da ko'zga tashlanib tursin */}
        {t.savol && (
          <div className="rounded-lg border border-sky-200 bg-sky-50 px-4 py-3">
            <div className="mb-0.5 text-xs font-semibold tracking-wide text-sky-800 uppercase">Inspektorga savol</div>
            <p className="font-medium text-sky-950">{t.savol}</p>
          </div>
        )}

        {t.tavsiya && (
          <p className="text-sm text-slate-600">
            <span className="font-semibold text-slate-700">Tavsiya:</span> {t.tavsiya}
          </p>
        )}

        {t.sanksiya && (
          <details className="group rounded-lg border border-slate-200">
            <summary className="flex cursor-pointer list-none flex-wrap items-baseline gap-x-3 px-4 py-2.5">
              <span className="text-xs font-semibold tracking-wide text-slate-500 uppercase">Taxminiy jarima</span>
              <span className="text-lg font-bold">{fineSom(t.sanksiya)}</span>
              <span className="text-sm text-slate-500">({fineBhm(t.sanksiya)})</span>
              <span className="ml-auto inline-flex items-center gap-1 self-center text-xs text-slate-400 group-open:hidden">
                asosi <Chevron className="size-3.5" />
              </span>
            </summary>
            <div className="space-y-2 px-4 pb-3">
              {t.sanksiya.izoh && <p className="text-sm text-slate-600">{t.sanksiya.izoh}</p>}
              {t.sanksiya.iqtiboslar.map((q, i) => (
                <QuoteBlock key={i} excerpt={q} />
              ))}
            </div>
          </details>
        )}

        {t.oxshash_qarorlar.length > 0 && (
          <div>
            <div className="mb-2 text-xs font-semibold tracking-wide text-slate-500 uppercase">
              Qo'mitaning o'xshash qarorlari
            </div>
            <ul className="space-y-2">
              {t.oxshash_qarorlar.map((q) => (
                <li key={q.id} className="rounded-lg bg-slate-50 px-3 py-2 text-sm">
                  <div className="font-medium text-slate-800">{q.holat}</div>
                  <div className="text-slate-600">Natija: {q.natija}</div>
                  <div className="mt-0.5 text-xs text-slate-500">
                    {date(q.sana)} · {q.manba_turi} ·{' '}
                    <SourceTag source={q.manba} />
                  </div>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>

      {/* Inspektor qarori */}
      <footer className="no-print flex flex-wrap items-center gap-2 border-t border-slate-100 bg-slate-50/60 px-5 py-3">
        <input
          value={note}
          onChange={(e) => setNote(e.target.value)}
          onClick={(e) => e.stopPropagation()}
          placeholder="Izoh (ixtiyoriy)"
          className="min-w-40 flex-1 rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm"
        />
        <button
          type="button"
          disabled={sending !== null}
          onClick={(e) => (e.stopPropagation(), onDown('tasdiqlash'))}
          className={`rounded-md px-4 py-1.5 text-sm font-semibold disabled:opacity-60 ${
            decision?.qaror === 'tasdiqlash'
              ? 'bg-slate-900 text-white'
              : 'border border-slate-900 bg-white text-slate-900 hover:bg-slate-100'
          }`}
        >
          {sending === 'tasdiqlash' ? 'Yuborilmoqda…' : '✓ Tasdiqlash'}
        </button>
        <button
          type="button"
          disabled={sending !== null}
          onClick={(e) => (e.stopPropagation(), onDown('rad_etish'))}
          className={`rounded-md px-4 py-1.5 text-sm font-semibold disabled:opacity-60 ${
            decision?.qaror === 'rad_etish'
              ? 'bg-slate-600 text-white'
              : 'border border-slate-400 bg-white text-slate-700 hover:bg-slate-100'
          }`}
        >
          {sending === 'rad_etish' ? 'Yuborilmoqda…' : '✕ Rad etish'}
        </button>
        {error && <p className="w-full text-sm text-qizil">{error}</p>}
      </footer>
    </article>
  )
}

/** Manba havola bo'lsa (domen bilan boshlansa), bosiladigan qilamiz. */
function SourceTag({ source }: { source: string }) {
  const link = /^https?:\/\//.test(source) ? source : /^[\w-]+(\.[\w-]+)+\//.test(source) ? `https://${source}` : null
  if (!link) return <span>{source}</span>
  return (
    <a href={link} target="_blank" rel="noreferrer noopener" className="underline hover:text-slate-800">
      {source}
    </a>
  )
}
