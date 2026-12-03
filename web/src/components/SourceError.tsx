// Manbaning oxirgi xatosi: qisqa, tushunarli yozuv (vaqtinchalik — sariq, admin aralashuvi kerak — qizil).
// To'liq texnik matn faqat ⓘ bosilganda, vaqt mahalliy formatda.
import { useEffect, useRef, useState } from 'react'
import { localTime } from '../lib/format'
import type { SourceErrorInfo } from '../lib/monitoring'

export function SourceErrorLabel({ e, className = '' }: { e?: SourceErrorInfo | null; className?: string }) {
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLSpanElement>(null)
  useEffect(() => {
    if (!open) return
    const close = (ev: MouseEvent) => box.current && !box.current.contains(ev.target as Node) && setOpen(false)
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [open])
  if (!e) return <span className="text-slate-400">—</span>
  const tone = e.daraja === 'admin' ? 'text-qizil' : 'text-amber-700'
  return (
    <span ref={box} className={`relative inline-flex items-start gap-1 text-xs ${tone} ${className}`}>
      <span className="font-medium">{e.qisqa}</span>
      <button
        type="button"
        onClick={() => setOpen(!open)}
        aria-label="Texnik tafsilot"
        aria-expanded={open}
        className="shrink-0 rounded-full px-0.5 text-slate-400 hover:text-slate-700"
      >
        ⓘ
      </button>
      {open && (
        <span
          role="dialog"
          className="absolute top-5 right-0 z-20 w-80 max-w-[80vw] rounded-lg border border-slate-200 bg-white p-3 text-left text-xs font-normal text-slate-700 shadow-lg"
        >
          {e.vaqt && <span className="mb-1 block font-semibold text-slate-900">{localTime(e.vaqt)}</span>}
          <span className="block break-words whitespace-pre-wrap">{e.toliq}</span>
          {e.tur === 'chegara' && (
            <span className="mt-2 block text-slate-500">Manba xato emas: Instagram API chegarasi tiklangach o'zi qayta tekshiriladi.</span>
          )}
        </span>
      )}
    </span>
  )
}
