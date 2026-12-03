// Qonundan so'zma-so'z iqtibos. Matn o'zgartirilmaydi, "[…]" ham shundayligicha (docs/14, 6-bo'lim).
import { Link } from 'react-router'
import type { Quote } from '../lib/types'

export function QuoteBlock({ excerpt }: { excerpt: Quote }) {
  return (
    <figure className="rounded-lg border-l-4 border-slate-400 bg-slate-50 px-4 py-3">
      <figcaption className="mb-1 flex flex-wrap items-baseline justify-between gap-x-3 text-xs font-semibold tracking-wide text-slate-500 uppercase">
        <span>
          {excerpt.modda}-modda. {excerpt.modda_nomi}
        </span>
        <Link
          to={`/qonun/${excerpt.modda}?p=${excerpt.paragraflar.join(',')}`}
          onClick={(e) => e.stopPropagation()}
          className="no-print font-medium tracking-normal text-brand normal-case hover:underline"
        >
          Qonunda ochish →
        </Link>
      </figcaption>
      <blockquote className="font-serif text-[15px] leading-relaxed text-slate-800">«{excerpt.iqtibos}»</blockquote>
    </figure>
  )
}

export function Quotes({ quotes }: { quotes: Quote[] }) {
  if (quotes.length === 0) return null
  return (
    <div className="space-y-2">
      {quotes.map((q, i) => (
        <QuoteBlock key={i} excerpt={q} />
      ))}
    </div>
  )
}
