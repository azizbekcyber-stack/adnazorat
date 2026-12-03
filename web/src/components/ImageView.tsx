// Rasm ustida topilma ramkalari. SVG viewBox = rasmning asl o'lchami, masshtabni brauzer qiladi (docs/14, 6-bo'lim).
import { useState } from 'react'
import { SEVERITY_ORDER } from '../lib/format'
import type { Report, Box } from '../lib/types'

const STROKE: Record<string, string> = { QIZIL: 'var(--color-qizil)', SARIQ: 'var(--color-sariq)', YASHIL: 'var(--color-yashil)' }

interface Props {
  report: Report
  src: string
  selected: string | null
  select: (id: string) => void
}

export function ImageView({ report, src, selected, select }: Props) {
  const [size, setSize] = useState<[number, number] | null>(null)
  const [w, h] = size ?? report.ocr?.olcham ?? [0, 0]
  const ocr = report.ocr

  // Og'ir topilma ramkasi ustda chizilsin: avval SARIQ, keyin QIZIL.
  const boxes = report.topilmalar
    .flatMap((t) => (t.rasmdagi_joylar ?? []).map((r) => ({ t, r })))
    .sort((a, b) => SEVERITY_ORDER[a.t.daraja] - SEVERITY_ORDER[b.t.daraja])

  const points = (r: Box) => r.map(([x, y]) => `${x},${y}`).join(' ')
  const line = Math.max(2, Math.round(Math.max(w, h) / 300))

  return (
    <div className="space-y-4">
      <div className="relative overflow-hidden rounded-lg border border-slate-200 bg-slate-100">
        <img
          src={src}
          alt="Tekshirilgan reklama rasmi"
          className="block h-auto w-full"
          onLoad={(e) => setSize([e.currentTarget.naturalWidth, e.currentTarget.naturalHeight])}
        />
        {w > 0 && (
          <svg viewBox={`0 0 ${w} ${h}`} className="absolute inset-0 size-full" preserveAspectRatio="none">
            {boxes.map(({ t, r }, i) => {
              const active = selected === null || selected === t.id
              return (
                <polygon
                  key={i}
                  points={points(r)}
                  fill={STROKE[t.daraja]}
                  fillOpacity={selected === t.id ? 0.18 : 0.06}
                  stroke={STROKE[t.daraja]}
                  strokeWidth={line}
                  strokeDasharray={t.daraja === 'SARIQ' ? `${line * 4} ${line * 2}` : undefined}
                  opacity={active ? 1 : 0.35}
                  className="cursor-pointer"
                  onClick={() => select(t.id)}
                >
                  <title>
                    {t.id}: {t.nomi}
                  </title>
                </polygon>
              )
            })}
          </svg>
        )}
      </div>

      {ocr && (
        <div>
          <div className="mb-2 flex flex-wrap items-baseline gap-x-3 text-xs font-semibold tracking-wide text-slate-500 uppercase">
            <span>OCR o'qigan satrlar</span>
            <span className="font-normal normal-case">
              {ocr.satrlar.length} satr · {Math.round(ocr.vaqt_ms)} ms
              {ocr.oqilmagan_bloklar > 0 && ` · o'qilmagan bloklar: ${ocr.oqilmagan_bloklar}`}
            </span>
          </div>
          <ol className="space-y-1 text-sm">
            {ocr.satrlar.map((s, i) => {
              const small = ocr.mayda_satrlar.includes(i)
              return (
                <li key={i} className="flex items-baseline gap-2 rounded bg-white px-2 py-1">
                  <span className="w-5 shrink-0 text-right text-xs text-slate-400">{i + 1}</span>
                  <span className={`flex-1 ${small ? 'text-xs' : ''}`}>{s.matn}</span>
                  {small && (
                    <span className="shrink-0 rounded bg-sariq-bg px-1.5 text-xs font-semibold text-sariq">mayda shrift</span>
                  )}
                  <span className="shrink-0 text-xs text-slate-400">{Math.round(s.ishonch * 100)}%</span>
                </li>
              )
            })}
          </ol>
        </div>
      )}
    </div>
  )
}
