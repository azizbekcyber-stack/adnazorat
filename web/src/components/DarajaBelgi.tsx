// Daraja belgisi: rang + ikonka + so'z, rangni ajrata olmaydiganlar ham tushunsin (docs/14, 3-bo'lim).
import { DARAJA_MATN } from '../lib/format'
import { DARAJA_KLASS } from '../lib/daraja'
import type { Daraja } from '../lib/types'

export function DarajaIkonka({ daraja, className = 'size-5' }: { daraja: Daraja; className?: string }) {
  const umumiy = {
    className,
    viewBox: '0 0 24 24',
    fill: 'none',
    stroke: 'currentColor',
    strokeWidth: 2.2,
    strokeLinecap: 'round' as const,
    strokeLinejoin: 'round' as const,
    'aria-hidden': true,
  }
  if (daraja === 'QIZIL')
    // Sakkiz burchak (to'xtash belgisi) ichida X
    return (
      <svg {...umumiy}>
        <path d="M8 2h8l6 6v8l-6 6H8l-6-6V8z" />
        <path d="M9 9l6 6M15 9l-6 6" />
      </svg>
    )
  if (daraja === 'SARIQ')
    // Uchburchak ichida undov
    return (
      <svg {...umumiy}>
        <path d="M12 3L2 21h20z" />
        <path d="M12 10v5M12 18h.01" />
      </svg>
    )
  // Doira ichida belgi
  return (
    <svg {...umumiy}>
      <circle cx="12" cy="12" r="10" />
      <path d="M7.5 12.5l3 3 6-6.5" />
    </svg>
  )
}

export function DarajaBelgi({ daraja, katta = false }: { daraja: Daraja; katta?: boolean }) {
  const k = DARAJA_KLASS[daraja]
  if (katta)
    return (
      <div className={`inline-flex items-center gap-3 rounded-xl border-2 px-5 py-3 ${k.fon} ${k.chegara} ${k.matn}`}>
        <DarajaIkonka daraja={daraja} className="size-10" />
        <div>
          <div className="text-3xl leading-none font-extrabold tracking-wide">{DARAJA_MATN[daraja].nomi}</div>
          <div className="mt-1 text-sm font-medium">{DARAJA_MATN[daraja].tavsif}</div>
        </div>
      </div>
    )
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-xs font-bold tracking-wide ${k.fon} ${k.chegara} ${k.matn}`}
    >
      <DarajaIkonka daraja={daraja} className="size-3.5" />
      {DARAJA_MATN[daraja].nomi}
    </span>
  )
}
