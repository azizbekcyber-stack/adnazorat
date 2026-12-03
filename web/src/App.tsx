// HashRouter: server web/dist ni o'zi beradi, qo'shimcha sozlamasiz har qanday sahifa to'g'ridan-to'g'ri ochiladi.
import { useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { HashRouter, Link, NavLink, Route, Routes, useLocation } from 'react-router'
import { NotificationBell } from './components/NotificationBell'
import { UserBadge } from './components/UserBadge'
import { ErrorBoundary } from './components/ErrorBoundary'
import { health } from './lib/api'
import { LLM_MODE } from './lib/format'
import type { Health } from './lib/types'
import { Benchmark } from './pages/Benchmark'
import { AlertPage } from './pages/Alert'
import { ChannelHistoryPage } from './pages/ChannelHistory'
import { MonitoringPage } from './pages/Monitoring'
import { ResultPage } from './pages/Result'
import { Panel } from './pages/Panel'
import { LawPage } from './pages/Law'
import { HistoryPage } from './pages/History'
import { CheckPage } from './pages/Check'
import { LinkCheckPage } from './pages/LinkCheck'
import { SourceProfilePage } from './pages/SourceProfile'
import { AdvertisersPage } from './pages/Advertisers'
import { AdvertiserPage } from './pages/Advertiser'
import { CreativePage } from './pages/Creative'
import { useFeatures } from './lib/network'

// Benchmark va Kanal tarixi menyuda emas: footer'da va Tarix sahifasida havola.
const SECTIONS = [
  { to: '/', label: 'Panel', end: true },
  { to: '/kuzatuv', label: 'Navbat' },
  { to: '/tekshirish', label: 'Tekshirish' },
  { to: '/manbalar', label: 'Manbalar' },
  { to: '/tarix', label: 'Tarix' },
  { to: '/qonun', label: 'Qonun' },
]
// TARMOQ=1 bo'lsagina (serverdagi .env): Manbalar dan keyin
const ADVERTISERS: { to: string; label: string; end?: boolean; title?: string } = {
  to: '/beruvchilar',
  label: 'Beruvchilar',
  title: 'Reklama beruvchilar',
}

/** LLM qayerda ishlaydi: Claude va DeepSeek - bulut (noaniq holatlar chetga chiqadi), Ollama va qoidalar - lokal. */
const CLOUD = new Set(['claude', 'claude_only', 'deepseek'])

/** Har bir sahifa o'z xato chegarasida (yangi manzilda qayta tiklanadi): bitta sahifa yiqilsa, menyu ishlayveradi. */
function PageBoundary({ children }: { children: ReactNode }) {
  const { pathname } = useLocation()
  return (
    <ErrorBoundary key={pathname} scope={pathname}>
      {children}
    </ErrorBoundary>
  )
}

export default function App() {
  return (
    <HashRouter>
      <header className="no-print sticky top-0 z-20 border-b border-slate-200 bg-white/90 backdrop-blur">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-3 px-4 md:flex-nowrap lg:gap-x-6">
          <NavLink to="/" className="flex shrink-0 items-center gap-2 py-2 font-bold tracking-tight md:py-3">
            <Logo />
            <span className="md:hidden lg:inline">Reklama nazorati</span>
          </NavLink>
          <Menu />
          <div className="ml-auto flex shrink-0 items-center gap-3 md:ml-0">
            <UserBadge />
            <NotificationBell />
            <ServerStatus />
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-7xl px-4 py-6 sm:py-8">
        <PageBoundary>
          <Routes>
          <Route path="/" element={<Panel />} />
          <Route path="/tekshirish" element={<CheckPage />} />
          <Route path="/natija/:id" element={<ResultPage />} />
          <Route path="/tekshiruv/:id" element={<LinkCheckPage />} />
          <Route path="/kuzatuv" element={<MonitoringPage section="bildirishnomalar" />} />
          <Route path="/manbalar" element={<MonitoringPage section="manbalar" />} />
          <Route path="/kuzatuv/:id" element={<AlertPage />} />
          <Route path="/manba/:id" element={<SourceProfilePage />} />
          <Route path="/tarix" element={<HistoryPage />} />
          <Route path="/kanal" element={<ChannelHistoryPage />} />
          <Route path="/qonun" element={<LawPage />} />
          <Route path="/qonun/:modda" element={<LawPage />} />
          <Route path="/benchmark" element={<Benchmark />} />
          <Route path="/beruvchilar" element={<AdvertisersPage />} />
          <Route path="/beruvchi/:id" element={<AdvertiserPage />} />
          <Route path="/kreativ/:id" element={<CreativePage />} />
          <Route path="*" element={<p className="py-16 text-center text-slate-500">Sahifa topilmadi.</p>} />
          </Routes>
        </PageBoundary>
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
function Menu() {
  const ref = useRef<HTMLElement>(null)
  const { pathname } = useLocation()
  const features = useFeatures()
  const sections: { to: string; label: string; end?: boolean; title?: string }[] = features.tarmoq
    ? [...SECTIONS.slice(0, 4), ADVERTISERS, ...SECTIONS.slice(4)]
    : SECTIONS
  useEffect(() => {
    ref.current?.querySelector('[aria-current="page"]')?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
  }, [pathname])
  return (
    <nav
      ref={ref}
      className="order-last -mx-4 -mb-px flex w-[calc(100%+2rem)] min-w-0 overflow-x-auto border-t border-slate-100 px-2 text-[13px] sm:text-sm md:order-none md:mx-0 md:w-auto md:flex-1 md:border-t-0 md:px-0 lg:gap-1"
    >
      {sections.map((b) => (
        <NavLink
          key={b.to}
          to={b.to}
          end={b.end}
          title={b.title}
          className={({ isActive }) =>
            `shrink-0 border-b-2 px-1.5 py-3 font-medium whitespace-nowrap transition sm:px-2.5 md:py-4 lg:px-3 ${
              isActive ? 'border-brand text-brand' : 'border-transparent text-slate-600 hover:text-slate-900'
            }`
          }
        >
          {b.label}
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
function ServerStatus() {
  const [h, setH] = useState<Health | null | undefined>(undefined)
  useEffect(() => {
    let cancelled = false
    const check = () =>
      health()
        .then((x) => !cancelled && setH(x))
        .catch(() => !cancelled && setH(null))
    check()
    const t = setInterval(check, 15000)
    return () => {
      cancelled = true
      clearInterval(t)
    }
  }, [])

  if (h === undefined) return null
  const ok = h !== null
  const spot = ok ? (CLOUD.has(h.rejim.llm) ? 'bulut' : 'lokal') : ''
  const title = ok
    ? `Server ${h.versiya} · ${h.qoidalar} qoida · ${h.rejim.provayder ?? LLM_MODE[h.rejim.llm] ?? h.rejim.llm} (${
        spot === 'bulut' ? "bulut: noaniq holatlar chetga yuboriladi" : "lokal: ma'lumot chetga chiqmaydi"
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
      <span className="hidden xl:inline">{ok ? `Server · ${h.rejim.provayder ?? LLM_MODE[h.rejim.llm] ?? h.rejim.llm} · ${spot}` : 'Server oflayn'}</span>
    </div>
  )
}
