// Kuzatuv manbasi platformasi: oddiy chiziqli belgilar (brend logotiplari emas) va nomi.
import type { ReactNode } from 'react'
import { PLATFORMA, type Platforma } from '../lib/kuzatuv'

const YOL: Record<Platforma, ReactNode> = {
  tv: (
    <>
      <rect x="3" y="5" width="18" height="12" rx="2" />
      <path d="M8 21h8M12 17v4" />
    </>
  ),
  instagram: (
    <>
      <rect x="3.5" y="3.5" width="17" height="17" rx="5" />
      <circle cx="12" cy="12" r="4" />
      <circle cx="17" cy="7" r="0.6" fill="currentColor" />
    </>
  ),
  telegram: <path d="M21 4L3 11.5l6 2.2M21 4l-3 16-6.5-5.3M21 4L9 13.7m0 0V19l2.5-3.3" />,
  youtube: (
    <>
      <rect x="2.5" y="5.5" width="19" height="13" rx="4" />
      <path d="M10 9.5v5l4.5-2.5z" fill="currentColor" />
    </>
  ),
  tiktok: <path d="M14 3v11.5a3.5 3.5 0 1 1-3.5-3.5M14 3c.5 2.6 2.4 4.4 5 4.6" />,
  sayt: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M3 12h18M12 3c2.5 2.6 3.7 5.6 3.7 9s-1.2 6.4-3.7 9c-2.5-2.6-3.7-5.6-3.7-9S9.5 5.6 12 3z" />
    </>
  ),
}

export function PlatformaIkonka({ platforma, className = 'size-4' }: { platforma: Platforma; className?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      className={className}
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-label={PLATFORMA[platforma]}
      role="img"
    >
      {YOL[platforma]}
    </svg>
  )
}

/** Belgi va nomi, matn rangida. */
export function PlatformaBelgi({ platforma }: { platforma: Platforma }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <PlatformaIkonka platforma={platforma} />
      {PLATFORMA[platforma]}
    </span>
  )
}
