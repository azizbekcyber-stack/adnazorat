// Sarlavhadagi "👤 ism": audit logga yoziladigan ism (brauzerda saqlanadi). Kiritilmagan bo'lsa serverda "admin".
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { ADMIN_EVENT, getAdmin, saveAdmin } from '../lib/monitoring'

export function UserBadge() {
  const [name, setName] = useState(getAdmin().name)
  const [open, setOpen] = useState(false)
  const [draft, setDraft] = useState(name)
  const box = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const sync = () => setName(getAdmin().name)
    window.addEventListener(ADMIN_EVENT, sync)
    return () => window.removeEventListener(ADMIN_EVENT, sync)
  }, [])
  useEffect(() => {
    if (!open) return
    const close = (e: MouseEvent) => box.current && !box.current.contains(e.target as Node) && setOpen(false)
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [open])

  function save(e: FormEvent) {
    e.preventDefault()
    saveAdmin(getAdmin().key, draft.trim())
    setOpen(false)
  }

  return (
    <div ref={box} className="relative">
      <button
        type="button"
        onClick={() => (setDraft(name), setOpen(!open))}
        aria-haspopup="dialog"
        aria-expanded={open}
        title="Audit logga yoziladigan ism"
        className="flex max-w-40 items-center gap-1 rounded-full px-2 py-1 text-sm text-slate-600 hover:bg-slate-100 hover:text-slate-900"
      >
        <span aria-hidden>👤</span>
        <span className="truncate">{name || 'Ism kiriting'}</span>
      </button>
      {open && (
        <form
          role="dialog"
          aria-label="Ism"
          onSubmit={save}
          className="absolute right-0 z-30 mt-2 w-64 space-y-2 rounded-xl border border-slate-200 bg-white p-3 shadow-lg"
        >
          <label className="block text-xs font-medium text-slate-600" htmlFor="audit-ism">
            Ismingiz (audit logda shu yoziladi)
          </label>
          <input
            id="audit-ism"
            autoFocus
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            placeholder="masalan: A. Karimov"
            className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm"
          />
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setOpen(false)} className="rounded-lg px-3 py-1.5 text-sm text-slate-600 hover:bg-slate-100">
              Bekor
            </button>
            <button type="submit" className="rounded-lg bg-brand px-3 py-1.5 text-sm font-semibold text-white hover:bg-brand-hover">
              Saqlash
            </button>
          </div>
        </form>
      )}
    </div>
  )
}
