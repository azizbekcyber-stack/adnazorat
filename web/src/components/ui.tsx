// Umumiy kichik UI qismlari: karta, tugma, maydon, yuklanish, xato, bo'sh holat.
import type { ButtonHTMLAttributes, ReactNode } from 'react'

export function Card({ children, className = '' }: { children: ReactNode; className?: string }) {
  return <section className={`rounded-2xl border border-slate-200 bg-white p-5 shadow-sm sm:p-6 ${className}`}>{children}</section>
}

export function SectionTitle({ children, className = '' }: { children: ReactNode; className?: string }) {
  return <h2 className={`text-xs font-semibold tracking-wide text-slate-500 uppercase ${className}`}>{children}</h2>
}

export function PageHeader({ title, description, children }: { title: string; description?: ReactNode; children?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">{title}</h1>
        {description && <p className="mt-1 text-slate-600">{description}</p>}
      </div>
      {children}
    </div>
  )
}

type Kind = 'asosiy' | 'ikkinchi' | 'oddiy'

const BUTTON_CLASS: Record<Kind, string> = {
  asosiy: 'bg-brand text-white hover:bg-brand-hover disabled:bg-slate-300',
  ikkinchi: 'border border-slate-300 bg-white text-slate-800 hover:bg-slate-50 disabled:opacity-50',
  oddiy: 'text-slate-600 hover:bg-slate-100 hover:text-slate-900 disabled:opacity-50',
}

export function Button({
  variant: kind = 'asosiy',
  loading = false,
  className = '',
  children,
  ...p
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Kind; loading?: boolean }) {
  return (
    <button
      type="button"
      {...p}
      disabled={p.disabled || loading}
      className={`inline-flex items-center justify-center gap-2 rounded-lg px-4 py-2.5 text-sm font-semibold transition disabled:cursor-not-allowed ${BUTTON_CLASS[kind]} ${className}`}
    >
      {loading && <Spinner className="size-4" />}
      {children}
    </button>
  )
}

/** Ochiladigan bo'limlar uchun strelka (select strelkasi bilan bir xil shakl). ochiq: yuqoriga qaraydi. */
export function Chevron({ open = false, className = 'size-4' }: { open?: boolean; className?: string }) {
  return (
    <svg
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
      className={`shrink-0 text-slate-400 transition-transform ${open ? 'rotate-180' : ''} ${className}`}
    >
      <path d="M6 8l4 4 4-4" />
    </svg>
  )
}

export function Spinner({ className = 'size-6' }: { className?: string }) {
  return (
    <svg className={`animate-spin ${className}`} viewBox="0 0 24 24" fill="none" aria-hidden>
      <circle cx="12" cy="12" r="10" stroke="currentColor" strokeOpacity="0.2" strokeWidth="3" />
      <path d="M22 12a10 10 0 0 0-10-10" stroke="currentColor" strokeWidth="3" strokeLinecap="round" />
    </svg>
  )
}

export function Loading({ text = 'Yuklanmoqda…' }: { text?: string }) {
  return (
    <div className="flex items-center justify-center gap-3 py-16 text-slate-500" role="status">
      <Spinner />
      {text}
    </div>
  )
}

export function ErrorBlock({ children, title = 'Xatolik' }: { children: ReactNode; title?: string }) {
  return (
    <div role="alert" className="rounded-xl border border-qizil/40 bg-qizil-bg px-4 py-3 text-sm text-qizil">
      <span className="font-semibold">{title}:</span> {children}
    </div>
  )
}

export function Notice({ children }: { children: ReactNode }) {
  return <div className="rounded-xl border border-slate-200 bg-slate-100 px-4 py-3 text-sm text-slate-700">{children}</div>
}

export function EmptyState({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="rounded-2xl border border-dashed border-slate-300 px-6 py-12 text-center">
      <p className="font-semibold text-slate-700">{title}</p>
      {children && <div className="mt-1 text-sm text-slate-500">{children}</div>}
    </div>
  )
}

export function Field({ label, optional, children, help }: { label: string; optional?: boolean; children: ReactNode; help?: string }) {
  return (
    <label className="block">
      <span className="mb-1.5 block text-sm font-medium text-slate-700">
        {label}
        {optional && <span className="font-normal text-slate-400"> (ixtiyoriy)</span>}
      </span>
      {children}
      {help && <span className="mt-1 block text-xs text-slate-500">{help}</span>}
    </label>
  )
}

// py-2.25: chegara bilan 40px, Tugma (py-2.5) bilan bir xil balandlik: yonma-yon turganda tekis
export const INPUT =
  'w-full rounded-lg border border-slate-300 bg-white px-3 py-2.25 text-sm placeholder:text-slate-400 focus:border-brand focus:ring-2 focus:ring-brand/20 focus:outline-none'

export function Stat({ label, value, note, emphasis }: { label: string; value: ReactNode; note?: ReactNode; emphasis?: string }) {
  return (
    <div className={`rounded-xl border bg-white px-4 py-3 ${emphasis ?? 'border-slate-200'}`}>
      <div className="text-xs font-medium text-slate-500">{label}</div>
      <div className="mt-0.5 text-2xl font-bold tabular-nums">{value}</div>
      {note && <div className="text-xs text-slate-500">{note}</div>}
    </div>
  )
}
