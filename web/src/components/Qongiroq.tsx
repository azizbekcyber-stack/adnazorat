// Sarlavhadagi qo'ng'iroqcha: o'qilmagan bildirishnomalar soni, oxirgilari ro'yxati va yangisi kelganda xabar.
import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Link, useLocation } from 'react-router'
import { nisbiyVaqt } from '../lib/format'
import { bildirishnomalarOl, yangilanishniKuzat, type BildirishnomaQator } from '../lib/kuzatuv'
import { DARAJA_KLASS } from '../lib/daraja'
import { DarajaIkonka } from './DarajaBelgi'
import { PlatformaIkonka } from './Platforma'

export function Qongiroq() {
  const [qatorlar, setQatorlar] = useState<BildirishnomaQator[]>([])
  const [ochiq, setOchiq] = useState(false)
  const [yangi, setYangi] = useState<BildirishnomaQator | null>(null)
  const korilgan = useRef<Set<string> | null>(null)
  const quti = useRef<HTMLDivElement>(null)
  const { pathname } = useLocation()

  useEffect(() => {
    let bekor = false
    const yukla = () =>
      bildirishnomalarOl()
        .then((r) => {
          if (bekor) return
          const qs = r.bildirishnomalar
          // Birinchi yuklanishda hech narsa e'lon qilinmaydi; keyin kelgan o'qilmaganlar xabar bo'lib chiqadi.
          if (korilgan.current) {
            const kelgan = qs.find((q) => !q.oqilgan && !korilgan.current!.has(q.id))
            if (kelgan) setYangi(kelgan)
          }
          korilgan.current = new Set(qs.map((q) => q.id))
          setQatorlar(qs)
        })
        .catch(() => {})
    yukla()
    const t = setInterval(yukla, 15_000)
    const off = yangilanishniKuzat(yukla)
    return () => {
      bekor = true
      clearInterval(t)
      off()
    }
  }, [])

  // Sahifa almashsa ro'yxat yopiladi.
  const [oldingiYol, setOldingiYol] = useState(pathname)
  if (oldingiYol !== pathname) {
    setOldingiYol(pathname)
    setOchiq(false)
  }

  useEffect(() => {
    if (!ochiq) return
    const bos = (e: MouseEvent) => !quti.current?.contains(e.target as Node) && setOchiq(false)
    const tugma = (e: KeyboardEvent) => e.key === 'Escape' && setOchiq(false)
    document.addEventListener('mousedown', bos)
    document.addEventListener('keydown', tugma)
    return () => {
      document.removeEventListener('mousedown', bos)
      document.removeEventListener('keydown', tugma)
    }
  }, [ochiq])

  useEffect(() => {
    if (!yangi) return
    const t = setTimeout(() => setYangi(null), 10_000)
    return () => clearTimeout(t)
  }, [yangi])

  const oqilmagan = qatorlar.filter((q) => !q.oqilgan)
  const royxat = (oqilmagan.length > 0 ? oqilmagan : qatorlar).slice(0, 5)

  return (
    <>
      <div ref={quti} className="relative shrink-0">
        <button
          type="button"
          onClick={() => setOchiq(!ochiq)}
          aria-label={`Bildirishnomalar: ${oqilmagan.length} ta o'qilmagan`}
          aria-expanded={ochiq}
          className={`relative flex size-9 items-center justify-center rounded-full transition ${
            ochiq ? 'bg-slate-100 text-slate-900' : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'
          }`}
        >
          <svg viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
            <path d="M6 8a6 6 0 1 1 12 0c0 7 3 9 3 9H3s3-2 3-9M10.3 21a1.94 1.94 0 0 0 3.4 0" />
          </svg>
          {oqilmagan.length > 0 && (
            <span className="absolute -top-0.5 -right-0.5 flex h-4.5 min-w-4.5 items-center justify-center rounded-full bg-qizil px-1 text-[11px] leading-none font-bold text-white ring-2 ring-white">
              {oqilmagan.length}
            </span>
          )}
        </button>

        {ochiq && (
          <div className="absolute right-0 z-30 mt-2 w-[min(24rem,calc(100vw-2rem))] overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xl">
            <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
              <span className="font-semibold">Bildirishnomalar</span>
              <span className="text-xs text-slate-500">
                {oqilmagan.length > 0 ? `${oqilmagan.length} ta yangi` : "Yangilari yo'q"}
              </span>
            </div>
            {royxat.length === 0 ? (
              <p className="px-4 py-8 text-center text-sm text-slate-500">Hozircha bildirishnoma yo'q.</p>
            ) : (
              <ul className="max-h-96 divide-y divide-slate-100 overflow-y-auto">
                {royxat.map((q) => (
                  <li key={q.id}>
                    <Link to={`/kuzatuv/${q.id}`} className="flex gap-3 px-4 py-3 hover:bg-slate-50">
                      <DarajaIkonka daraja={q.daraja} className={`mt-0.5 size-5 shrink-0 ${DARAJA_KLASS[q.daraja].matn}`} />
                      <div className="min-w-0 flex-1">
                        <p className={`line-clamp-2 text-sm leading-snug ${q.oqilgan ? 'text-slate-600' : 'font-semibold text-slate-900'}`}>
                          {q.sarlavha}
                        </p>
                        <p className="mt-0.5 flex items-center gap-1.5 text-xs text-slate-500">
                          <PlatformaIkonka platforma={q.manba.platforma} className="size-3.5" />
                          <span className="truncate">{q.manba.nomi}</span>
                          <span className="shrink-0">· {nisbiyVaqt(q.yaratilgan)}</span>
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
      {yangi &&
        createPortal(
          <div
            role="status"
            className="no-print fixed right-4 bottom-4 z-40 w-[min(24rem,calc(100vw-2rem))] rounded-2xl border border-slate-200 bg-white p-4 shadow-2xl"
          >
            <div className="flex items-start gap-3">
              <DarajaIkonka daraja={yangi.daraja} className={`mt-0.5 size-6 shrink-0 ${DARAJA_KLASS[yangi.daraja].matn}`} />
              <div className="min-w-0 flex-1">
                <p className="text-xs font-semibold tracking-wide text-slate-500 uppercase">Yangi qoidabuzarlik</p>
                <p className="mt-0.5 leading-snug font-semibold">{yangi.sarlavha}</p>
                <p className="mt-1 flex items-center gap-1.5 text-sm text-slate-500">
                  <PlatformaIkonka platforma={yangi.manba.platforma} />
                  {yangi.manba.nomi}
                </p>
                <Link
                  to={`/kuzatuv/${yangi.id}`}
                  onClick={() => setYangi(null)}
                  className="mt-2 inline-block text-sm font-semibold text-brand hover:underline"
                >
                  Ochish →
                </Link>
              </div>
              <button
                type="button"
                onClick={() => setYangi(null)}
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
