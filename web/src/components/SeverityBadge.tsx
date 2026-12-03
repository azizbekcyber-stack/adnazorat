// Daraja belgisi: rang + ikonka + so'z, rangni ajrata olmaydiganlar ham tushunsin (docs/14, 3-bo'lim).
import { SEVERITY_TEXT } from '../lib/format'
import { SEVERITY_CLASS } from '../lib/severity'
import type { Severity } from '../lib/types'

export function SeverityIcon({ severity, className = 'size-5' }: { severity: Severity; className?: string }) {
  const overall = {
    className,
    viewBox: '0 0 24 24',
    fill: 'none',
    stroke: 'currentColor',
    strokeWidth: 2.2,
    strokeLinecap: 'round' as const,
    strokeLinejoin: 'round' as const,
    'aria-hidden': true,
  }
  if (severity === 'QIZIL')
    // Sakkiz burchak (to'xtash belgisi) ichida X
    return (
      <svg {...overall}>
        <path d="M8 2h8l6 6v8l-6 6H8l-6-6V8z" />
        <path d="M9 9l6 6M15 9l-6 6" />
      </svg>
    )
  if (severity === 'SARIQ')
    // Uchburchak ichida undov
    return (
      <svg {...overall}>
        <path d="M12 3L2 21h20z" />
        <path d="M12 10v5M12 18h.01" />
      </svg>
    )
  // Doira ichida belgi
  return (
    <svg {...overall}>
      <circle cx="12" cy="12" r="10" />
      <path d="M7.5 12.5l3 3 6-6.5" />
    </svg>
  )
}

export function SeverityBadge({ severity, large = false }: { severity: Severity; large?: boolean }) {
  const k = SEVERITY_CLASS[severity]
  if (large)
    return (
      <div className={`inline-flex items-center gap-3 rounded-xl border-2 px-5 py-3 ${k.bg} ${k.border} ${k.text}`}>
        <SeverityIcon severity={severity} className="size-10" />
        <div>
          <div className="text-3xl leading-none font-extrabold tracking-wide">{SEVERITY_TEXT[severity].label}</div>
          <div className="mt-1 text-sm font-medium">{SEVERITY_TEXT[severity].description}</div>
        </div>
      </div>
    )
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-xs font-bold tracking-wide ${k.bg} ${k.border} ${k.text}`}
    >
      <SeverityIcon severity={severity} className="size-3.5" />
      {SEVERITY_TEXT[severity].label}
    </span>
  )
}
