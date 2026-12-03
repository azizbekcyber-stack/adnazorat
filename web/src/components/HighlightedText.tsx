// Reklama matni: topilma parchalari daraja rangida belgilanadi. Belgi bosilsa, shu topilma kartasi tanlanadi.
import { useMemo } from 'react'
import { primary, toChunks } from '../lib/highlight'
import type { Report } from '../lib/types'
import { SEVERITY_CLASS } from '../lib/severity'
import { maskNumbers } from '../lib/mask'

interface Props {
  report: Report
  selected: string | null
  select: (id: string) => void
}

export function HighlightedText({ report, selected, select }: Props) {
  const chunks = useMemo(() => toChunks(report), [report])

  return (
    <p className="text-lg leading-9 break-words whitespace-pre-wrap">
      {chunks.map((b, i) => {
        const a = primary(b.marks)
        if (!a) return <span key={i}>{maskNumbers(b.text)}</span>
        const ids = b.marks.map((x) => x.id)
        const dimmed = selected !== null && !ids.includes(selected)
        const color = a.severity ? SEVERITY_CLASS[a.severity].mark : 'bg-slate-200 decoration-slate-500'
        // Dalil (missing topilma): fonsiz, faqat punktir chiziq. Parcha: fon + chiziq.
        const style = a.evidence
          ? `underline decoration-dashed decoration-2 underline-offset-4 ${color.split(' ')[1]}`
          : `${color} underline decoration-2 underline-offset-4`
        const head = selected !== null && ids.includes(selected) ? 'ring-2 ring-slate-900/60' : ''
        return (
          <mark
            key={i}
            role="button"
            tabIndex={0}
            title={ids.join(', ')}
            onClick={() => select(a.id)}
            onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && (e.preventDefault(), select(a.id))}
            className={`cursor-pointer rounded px-0.5 text-inherit transition ${style} ${head} ${dimmed ? 'opacity-40' : ''}`}
          >
            {maskNumbers(b.text)}
          </mark>
        )
      })}
    </p>
  )
}
