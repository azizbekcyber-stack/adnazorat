// HashRouter: server web/dist ni o'zi beradi, qo'shimcha sozlamasiz har qanday sahifa to'g'ridan-to'g'ri ochiladi.
import { useEffect, useRef, useState } from 'react'
import { HashRouter, Link, NavLink, Route, Routes, useLocation } from 'react-router'
import { Qongiroq } from './components/Qongiroq'
import { health } from './lib/api'
import { LLM_REJIM } from './lib/format'
import type { Health } from './lib/types'
import { Benchmark } from './pages/Benchmark'
import { Bildirishnoma } from './pages/Bildirishnoma'
import { KanalTarixi } from './pages/KanalTarixi'
import { Kuzatuv } from './pages/Kuzatuv'
import { NatijaSahifa } from './pages/Natija'
import { Panel } from './pages/Panel'
import { Qonun } from './pages/Qonun'
import { Tarix } from './pages/Tarix'
import { Tekshirish } from './pages/Tekshirish'

// Benchmark va Kanal tarixi menyuda emas: footer'da va Tarix sahifasida havola.
const BOLIMLAR = [
  { to: '/', nomi: 'Panel', end: true },
  { to: '/kuzatuv', nomi: 'Navbat' },
  { to: '/tekshirish', nomi: 'Tekshirish' },
  { to: '/manbalar', nomi: 'Manbalar' },
  { to: '/tarix', nomi: 'Tarix' },
  { to: '/qonun', nomi: 'Qonun' },
]

/** LLM qayerda ishlaydi: Claude va DeepSeek - bulut (noaniq holatlar chetga chiqadi), Ollama va qoidalar - lokal. */
const BULUT = new Set(['claude', 'claude_only', 'deepseek'])

export default function App() {
  return (
    <HashRouter>
      <header className="no-print sticky top-0 z-20 border-b border-slate-200 bg-white/90 backdrop-blur">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-3 px-4 md:flex-nowrap lg:gap-x-6">
          <NavLink to="/" className="flex shrink-0 items-center gap-2 py-2 font-bold tracking-tight md:py-3">
            <Logo />
            <span className="md:hidden lg:inline">Reklama nazorati</span>
          </NavLink>
          <Menyu />
          <div className="ml-auto flex shrink-0 items-center gap-3 md:ml-0">
            <Qongiroq />
            <ServerHolati />
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-7xl px-4 py-6 sm:py-8">
        <Routes>
          <Route path="/" element={<Panel />} />
          <Route path="/tekshirish" element={<Tekshirish />} />
          <Route path="/natija/:id" element={<NatijaSahifa />} />
          <Route path="/kuzatuv" element={<Kuzatuv bolim="bildirishnomalar" />} />
          <Route path="/manbalar" element={<Kuzatuv bolim="manbalar" />} />
          <Route path="/kuzatuv/:id" element={<Bildirishnoma />} />
          <Route path="/tarix" element={<Tarix />} />
          <Route path="/kanal" element={<KanalTarixi />} />
          <Route path="/qonun" element={<Qonun />} />
          <Route path="/qonun/:modda" element={<Qonun />} />
          <Route path="/benchmark" element={<Benchmark />} />
          <Route path="*" element={<p className="py-16 text-center text-slate-500">Sahifa topilmadi.</p>} />
        </Routes>
      </main>
      <footer className="no-print border-t border-slate-200">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-4 gap-y-1 px-4 py-4 text-xs text-slate-500">
          <span>Reklama nazorati · O'RQ-776</span>
          <Link to="/benchmark" className="hover:text-slate-800 hover:underline">
            Benchmark
          </Link>
          <Link to="/kanal" className="hover:text-slate-800 hover:underline">
            Kanal tarixi
          </Link>
        </div>
      </footer>
    </HashRouter>
  )
}

/** Bo'limlar menyusi. Telefonda alohida qatorda (to'liq kenglikda), md dan boshlab logotip yonida.
 *  Sig'masa gorizontal aylantiriladi: faol bo'lim doim ko'rinadigan joyga suriladi. */
function Menyu() {
  const ref = useRef<HTMLElement>(null)
  const { pathname } = useLocation()
  useEffect(() => {
    ref.current?.querySelector('[aria-current="page"]')?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
  }, [pathname])
  return (
    <nav
      ref={ref}
      className="order-last -mx-4 -mb-px flex w-[calc(100%+2rem)] min-w-0 overflow-x-auto border-t border-slate-100 px-2 text-[13px] sm:text-sm md:order-none md:mx-0 md:w-auto md:flex-1 md:border-t-0 md:px-0 lg:gap-1"
    >
      {BOLIMLAR.map((b) => (
        <NavLink
          key={b.to}
          to={b.to}
          end={b.end}
          className={({ isActive }) =>
            `shrink-0 border-b-2 px-1.5 py-3 font-medium whitespace-nowrap transition sm:px-2.5 md:py-4 lg:px-3 ${
              isActive ? 'border-brand text-brand' : 'border-transparent text-slate-600 hover:text-slate-900'
            }`
          }
        >
          {b.nomi}
        </NavLink>
      ))}
    </nav>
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
  const joy = ok ? (BULUT.has(h.rejim.llm) ? 'bulut' : 'lokal') : ''
  const title = ok
    ? `Server ${h.versiya} · ${h.qoidalar} qoida · ${h.rejim.provayder ?? LLM_REJIM[h.rejim.llm] ?? h.rejim.llm} (${
        joy === 'bulut' ? "bulut: noaniq holatlar chetga yuboriladi" : "lokal: ma'lumot chetga chiqmaydi"
      })${h.pdf ? '' : " · PDF yo'q"}`
    : "Server ishlamayapti: faqat namunalar ochiladi"
  return (
    <div
      title={title}
      className={`flex shrink-0 items-center gap-2 rounded-full px-3 py-1 text-xs font-medium ${
        ok ? 'bg-yashil-bg text-yashil' : 'bg-slate-100 text-slate-500'
      }`}
    >
      <span className={`size-2 rounded-full ${ok ? 'bg-yashil' : 'bg-slate-400'}`} />
      <span className="hidden xl:inline">{ok ? `Server · ${h.rejim.provayder ?? LLM_REJIM[h.rejim.llm] ?? h.rejim.llm} · ${joy}` : 'Server oflayn'}</span>
    </div>
  )
}
