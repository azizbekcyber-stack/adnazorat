// Sarlavhadagi qo'ng'iroqcha: o'qilmagan bildirishnomalar soni, oxirgilari ro'yxati va yangisi kelganda xabar.
import { onReconnect } from '../lib/connection'
import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Link, useLocation } from 'react-router'
import { relativeTime } from '../lib/format'
import { getAlerts, onAlertsUpdated, type AlertRow } from '../lib/monitoring'
import { SEVERITY_CLASS } from '../lib/severity'
import { SeverityIcon } from './SeverityBadge'
import { PlatformIcon } from './Platform'

export function NotificationBell() {
  const [rows, setRows] = useState<AlertRow[]>([])
  const [open, setOpen] = useState(false)
  const [fresh, setFresh] = useState<AlertRow | null>(null)
  const seenIds = useRef<Set<string> | null>(null)
  const container = useRef<HTMLDivElement>(null)
  const { pathname } = useLocation()

  useEffect(() => {
    let cancelled = false
    const load = () =>
      getAlerts()
        .then((r) => {
          if (cancelled) return
          const qs = r.bildirishnomalar
          // Birinchi yuklanishda hech narsa e'lon qilinmaydi; keyin kelgan o'qilmaganlar xabar bo'lib chiqadi.
          if (seenIds.current) {
            const arrived = qs.find((q) => !q.oqilgan && !seenIds.current!.has(q.id))
            if (arrived) setFresh(arrived)
          }
          seenIds.current = new Set(qs.map((q) => q.id))
          setRows(qs)
        })
        .catch(() => {})
    load()
    const t = setInterval(load, 15_000)
    const off = onAlertsUpdated(load)
    const off2 = onReconnect(load) // uzilishdan keyin: faqat haqiqiy ro'yxat, hech qachon namuna
    return () => {
      cancelled = true
      clearInterval(t)
      off()
      off2()
    }
  }, [])

  // Sahifa almashsa ro'yxat yopiladi.
  const [prevPath, setPrevPath] = useState(pathname)
  if (prevPath !== pathname) {
    setPrevPath(pathname)
    setOpen(false)
  }

  useEffect(() => {
    if (!open) return
    const onDown = (e: MouseEvent) => !container.current?.contains(e.target as Node) && setOpen(false)
    const button = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false)
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', button)
    return () => {
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', button)
    }
  }, [open])

  useEffect(() => {
    if (!fresh) return
    const t = setTimeout(() => setFresh(null), 10_000)
    return () => clearTimeout(t)
  }, [fresh])

  const unread = rows.filter((q) => !q.oqilgan)
  const list = (unread.length > 0 ? unread : rows).slice(0, 5)

  return (
    <>
      <div ref={container} className="relative shrink-0">
        <button
          type="button"
          onClick={() => setOpen(!open)}
          aria-label={`Bildirishnomalar: ${unread.length} ta o'qilmagan`}
          aria-expanded={open}
          className={`relative flex size-9 items-center justify-center rounded-full transition ${
            open ? 'bg-slate-100 text-slate-900' : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'
          }`}
        >
          <svg viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
            <path d="M6 8a6 6 0 1 1 12 0c0 7 3 9 3 9H3s3-2 3-9M10.3 21a1.94 1.94 0 0 0 3.4 0" />
          </svg>
          {unread.length > 0 && (
            <span className="absolute -top-0.5 -right-0.5 flex h-4.5 min-w-4.5 items-center justify-center rounded-full bg-qizil px-1 text-[11px] leading-none font-bold text-white ring-2 ring-white">
              {unread.length}
            </span>
          )}
        </button>

        {open && (
          <div className="absolute right-0 z-30 mt-2 w-[min(24rem,calc(100vw-2rem))] overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xl">
            <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
              <span className="font-semibold">Bildirishnomalar</span>
              <span className="text-xs text-slate-500">
                {unread.length > 0 ? `${unread.length} ta yangi` : "Yangilari yo'q"}
              </span>
            </div>
            {list.length === 0 ? (
              <p className="px-4 py-8 text-center text-sm text-slate-500">Hozircha bildirishnoma yo'q.</p>
            ) : (
              <ul className="max-h-96 divide-y divide-slate-100 overflow-y-auto">
                {list.map((q) => (
                  <li key={q.id}>
                    <Link to={`/kuzatuv/${q.id}`} className="flex gap-3 px-4 py-3 hover:bg-slate-50">
                      <SeverityIcon severity={q.daraja} className={`mt-0.5 size-5 shrink-0 ${SEVERITY_CLASS[q.daraja].text}`} />
                      <div className="min-w-0 flex-1">
                        <p className={`line-clamp-2 text-sm leading-snug ${q.oqilgan ? 'text-slate-600' : 'font-semibold text-slate-900'}`}>
                          {q.sarlavha}
                        </p>
                        <p className="mt-0.5 flex items-center gap-1.5 text-xs text-slate-500">
                          <PlatformIcon platform={q.manba.platforma} className="size-3.5" />
                          <span className="truncate">{q.manba.nomi}</span>
                          <span className="shrink-0">· {relativeTime(q.yaratilgan)}</span>
                        </p>
                      </div>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
            <Link to="/kuzatuv" className="block border-t border-slate-100 px-4 py-2.5 text-center text-sm font-semibold text-brand hover:bg-slate-50">
              Hammasini ko'rish
            </Link>
          </div>
        )}
      </div>

      {/* Yangi bildirishnoma keldi. Portal: sarlavhadagi backdrop-blur fixed elementni o'ziga bog'lab qo'yadi. */}
      {fresh &&
        createPortal(
          <div
            role="status"
            className="no-print fixed right-4 bottom-4 z-40 w-[min(24rem,calc(100vw-2rem))] rounded-2xl border border-slate-200 bg-white p-4 shadow-2xl"
          >
            <div className="flex items-start gap-3">
              <SeverityIcon severity={fresh.daraja} className={`mt-0.5 size-6 shrink-0 ${SEVERITY_CLASS[fresh.daraja].text}`} />
              <div className="min-w-0 flex-1">
                <p className="text-xs font-semibold tracking-wide text-slate-500 uppercase">Yangi bildirishnoma</p>
                <p className="mt-0.5 leading-snug font-semibold">{fresh.sarlavha}</p>
                <p className="mt-1 flex items-center gap-1.5 text-sm text-slate-500">
                  <PlatformIcon platform={fresh.manba.platforma} />
                  {fresh.manba.nomi}
                </p>
                <Link
                  to={`/kuzatuv/${fresh.id}`}
                  onClick={() => setFresh(null)}
                  className="mt-2 inline-block text-sm font-semibold text-brand hover:underline"
                >
                  Ochish →
                </Link>
              </div>
              <button
                type="button"
                onClick={() => setFresh(null)}
                aria-label="Yopish"
                className="-mt-1 -mr-1 rounded-md p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
              >
                ✕
              </button>
            </div>
          </div>,
          document.body,
        )}
    </>
  )
}
