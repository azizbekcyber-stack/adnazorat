// HashRouter: server web/dist ni o'zi beradi, qo'shimcha sozlamasiz har qanday sahifa to'g'ridan-to'g'ri ochiladi.
import { useEffect, useState } from 'react'
import { HashRouter, NavLink, Route, Routes } from 'react-router'
import { Qongiroq } from './components/Qongiroq'
import { health } from './lib/api'
import { LLM_REJIM } from './lib/format'
import type { Health } from './lib/types'
import { Benchmark } from './pages/Benchmark'
import { Bildirishnoma } from './pages/Bildirishnoma'
import { KanalTarixi } from './pages/KanalTarixi'
import { Kuzatuv } from './pages/Kuzatuv'
import { NatijaSahifa } from './pages/Natija'
import { Qonun } from './pages/Qonun'
import { Tarix } from './pages/Tarix'
import { Tekshirish } from './pages/Tekshirish'

const BOLIMLAR = [
  { to: '/', nomi: 'Tekshirish', end: true },
  { to: '/kuzatuv', nomi: 'Kuzatuv' },
  { to: '/tarix', nomi: 'Tahlillar tarixi' },
  { to: '/kanal', nomi: 'Kanal tarixi' },
  { to: '/qonun', nomi: 'Qonun' },
  { to: '/benchmark', nomi: 'Benchmark' },
]

export default function App() {
  return (
    <HashRouter>
      <header className="no-print sticky top-0 z-20 border-b border-slate-200 bg-white/90 backdrop-blur">
        <div className="mx-auto flex max-w-7xl items-center gap-3 px-4 sm:gap-6">
          <NavLink to="/" className="flex shrink-0 items-center gap-2 py-3 font-bold tracking-tight">
            <Logo />
            <span className="hidden sm:inline">Reklama nazorati</span>
          </NavLink>
          <nav className="-mb-px flex min-w-0 flex-1 gap-1 overflow-x-auto text-sm">
            {BOLIMLAR.map((b) => (
              <NavLink
                key={b.to}
                to={b.to}
                end={b.end}
                className={({ isActive }) =>
                  `shrink-0 border-b-2 px-3 py-4 font-medium whitespace-nowrap transition ${
                    isActive ? 'border-brand text-brand' : 'border-transparent text-slate-600 hover:text-slate-900'
                  }`
                }
              >
                {b.nomi}
              </NavLink>
            ))}
          </nav>
          <Qongiroq />
          <ServerHolati />
        </div>
      </header>
      <main className="mx-auto max-w-7xl px-4 py-6 sm:py-8">
        <Routes>
          <Route path="/" element={<Tekshirish />} />
          <Route path="/natija/:id" element={<NatijaSahifa />} />
          <Route path="/kuzatuv" element={<Kuzatuv />} />
          <Route path="/kuzatuv/:id" element={<Bildirishnoma />} />
          <Route path="/tarix" element={<Tarix />} />
          <Route path="/kanal" element={<KanalTarixi />} />
          <Route path="/qonun" element={<Qonun />} />
          <Route path="/qonun/:modda" element={<Qonun />} />
          <Route path="/benchmark" element={<Benchmark />} />
          <Route path="*" element={<p className="py-16 text-center text-slate-500">Sahifa topilmadi.</p>} />
        </Routes>
      </main>
    </HashRouter>
  )
}

function Logo() {
  return (
    <svg viewBox="0 0 32 32" className="size-8" aria-hidden>
      <rect width="32" height="32" rx="8" className="fill-brand" />
      <path d="M9 16.5l4.5 4.5L23 11.5" fill="none" stroke="white" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

/** Server ulanganmi: har 15 soniyada /api/health. */
function ServerHolati() {
  const [h, setH] = useState<Health | null | undefined>(undefined)
  useEffect(() => {
    let bekor = false
    const tekshir = () =>
      health()
        .then((x) => !bekor && setH(x))
        .catch(() => !bekor && setH(null))
    tekshir()
    const t = setInterval(tekshir, 15000)
    return () => {
      bekor = true
      clearInterval(t)
    }
  }, [])

  if (h === undefined) return null
  const ok = h !== null
  const title = ok
    ? `Server ${h.versiya} · ${h.qoidalar} qoida · ${h.rejim.provayder ?? LLM_REJIM[h.rejim.llm] ?? h.rejim.llm}${h.pdf ? '' : " · PDF yo'q"}`
    : "Server ishlamayapti: faqat namunalar ochiladi"
  return (
    <div
      title={title}
      className={`flex shrink-0 items-center gap-2 rounded-full px-3 py-1 text-xs font-medium ${
        ok ? 'bg-yashil-bg text-yashil' : 'bg-slate-100 text-slate-500'
      }`}
    >
      <span className={`size-2 rounded-full ${ok ? 'bg-yashil' : 'bg-slate-400'}`} />
      <span className="hidden md:inline">{ok ? `Server · ${h.rejim.provayder ?? LLM_REJIM[h.rejim.llm] ?? h.rejim.llm}` : 'Server oflayn'}</span>
    </div>
  )
}
