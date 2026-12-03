// Reklama beruvchi profili (#/beruvchi/<id>, TARMOQ=1). Uslub manba profili bilan bir xil: sarlavha kartasi (nom,
// kategoriya, aliaslar, bir qatorlik xulosa, xavf belgisi, amallar; admin amallari ⋯ menyusida), ixcham
// ko'rsatkichlar qatori, postlar setkasi (eng muhim topilma yoki ish ochilmagan sababi, "Ish ochish"), blogerlar va
// kichik tarmoq, takrorlangan kreativlar, haftalik vaqt chizig'i.
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { PlatformIcon } from '../components/Platform'
import { Button, Card, ErrorBlock, Loading, SectionTitle } from '../components/ui'
import { startBulk } from '../lib/bulkCheck'
import { shortNumber, time } from '../lib/format'
import { addSource, type Platform } from '../lib/monitoring'
import {
  getAdvertiser,
  getNetwork,
  mergeAdvertisers,
  openCase,
  rejectAdvertiser,
  splitAdvertiser,
  useFeatures,
  type AdvertiserEdge,
  type AdvertiserPost,
  type AdvertiserProfile,
  type CardState,
} from '../lib/network'

const RISK: Record<'qizil' | 'sariq' | 'binafsha', { label: string; cls: string }> = {
  qizil: { label: 'Ochiq QIZIL', cls: 'bg-qizil text-white' },
  sariq: { label: 'Ochiq SARIQ', cls: 'bg-sariq text-white' },
  binafsha: { label: 'Yashirin reklama ehtimoli', cls: 'bg-purple-700 text-white' },
}

const CARD: Record<CardState, { label: string; cls: string }> = {
  qizil: { label: 'QIZIL', cls: 'bg-qizil text-white' },
  sariq: { label: 'SARIQ', cls: 'bg-sariq text-white' },
  ehtimol: { label: 'EHTIMOL', cls: 'bg-purple-700 text-white' },
  tasdiqlangan: { label: 'tasdiqlangan', cls: 'bg-slate-900 text-white' },
  oddiy: { label: 'oddiy', cls: 'bg-white/90 text-slate-700' },
  tekshirilmagan: { label: 'tekshirilmagan', cls: 'bg-slate-900/60 text-white' },
}

const RELATION_CLS: Record<string, string> = {
  homiylik: 'bg-amber-50 text-amber-800 ring-amber-200',
  "o'z akkaunti": 'bg-slate-100 text-slate-700 ring-slate-200',
  noaniq: 'bg-white text-slate-500 ring-slate-200',
}

export function AdvertiserPage() {
  const { id = '' } = useParams()
  return <AdvertiserView key={id} id={id} />
}

function AdvertiserView({ id }: { id: string }) {
  const [d, setD] = useState<AdvertiserProfile | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [tick, setTick] = useState(0)
  const [sp] = useSearchParams()
  const features = useFeatures()

  useEffect(() => {
    let alive = true
    getAdvertiser(id)
      .then((x) => alive && setD(x))
      .catch((e) => alive && setError(e instanceof Error ? e.message : String(e)))
    return () => {
      alive = false
    }
  }, [id, tick])

  // "Postlarni ko'rish" (graf paneli): ?bolim=postlar -> postlar setkasiga
  useEffect(() => {
    if (d && sp.get('bolim') === 'postlar') document.getElementById('postlar')?.scrollIntoView({ block: 'start' })
  }, [d, sp])

  if (error)
    return (
      <ErrorBlock title="Reklama beruvchi ochilmadi">
        {/topilmadi|404/i.test(error)
          ? "Bu reklama beruvchi topilmadi: u birlashtirilgan, ajratilgan yoki «reklama beruvchi emas» deb belgilangan bo'lishi mumkin."
          : error}{' '}
        <Link to="/beruvchilar" className="font-medium underline">
          Reklama beruvchilar ro'yxati
        </Link>
      </ErrorBlock>
    )
  if (!d) return <Loading />
  const reload = () => setTick((t) => t + 1)

  return (
    <div className="mx-auto max-w-6xl space-y-5">
      <Link to="/beruvchilar" className="inline-flex items-center gap-1 text-sm font-medium text-slate-600 hover:text-slate-900">
        ← Reklama beruvchilar
      </Link>

      <Header d={d} onChanged={reload} />
      <Metrics d={d} />

      <div className="grid gap-5 lg:grid-cols-3">
        <section id="postlar" className="scroll-mt-24 space-y-3 lg:col-span-2" aria-label="Postlar">
          <SectionTitle>Postlar ({d.postlar_royxati.length})</SectionTitle>
          {d.postlar_royxati.length === 0 ? (
            <Card>
              <p className="text-sm text-slate-500">Bu reklama beruvchining posti hali yo'q.</p>
            </Card>
          ) : (
            <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3">
              {d.postlar_royxati.map((p) => (
                <PostCard key={`${p.kanal}/${p.havola ?? p.hisobot}`} p={p} onOpened={reload} />
              ))}
            </ul>
          )}
        </section>
        <aside className="space-y-5">
          <Sources d={d} />
          <MiniNetwork d={d} />
        </aside>
      </div>

      {features.kreativ && <Creatives d={d} />}
      <Timeline d={d} />
    </div>
  )
}

// ------------------------------------------------------------------ sarlavha

function Header({ d, onChanged }: { d: AdvertiserProfile; onChanged: () => void }) {
  const navigate = useNavigate()
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [note, setNote] = useState<string | null>(null)
  const sources = d.boglanishlar.map((e) => e.manba_id)
  const own = d.oz_akkaunt

  async function checkAll() {
    setBusy('check')
    setError(null)
    try {
      const job = await startBulk(sources, { rejim: 'n', n: 10 })
      navigate(`/tekshiruv/${job.id}`)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
      setBusy(null)
    }
  }

  async function addOwn() {
    if (!own) return
    setBusy('own')
    setError(null)
    try {
      await addSource({
        platforma: own.platforma as 'instagram' | 'telegram',
        username: own.username,
        turi: 'brend',
        izoh: `${d.nomi}: brendning o'z akkaunti`,
      })
      setNote(`@${own.username} kuzatuvga qo'shildi (brend).`)
      onChanged()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(null)
    }
  }

  return (
    <Card className="space-y-4">
      <div className="flex flex-wrap items-start gap-4 sm:gap-6">
        <div
          className={`flex size-16 shrink-0 items-center justify-center rounded-2xl text-2xl font-bold text-white sm:size-20 ${
            d.xavf === 'qizil' ? 'bg-qizil' : d.xavf === 'sariq' ? 'bg-sariq' : d.xavf === 'binafsha' ? 'bg-purple-700' : 'bg-slate-400'
          }`}
          aria-hidden
        >
          {d.nomi.slice(0, 1).toUpperCase()}
        </div>
        <div className="min-w-0 flex-1 basis-64 space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-2xl font-bold tracking-tight text-slate-900">{d.nomi}</h1>
            {d.kategoriya && <span className="rounded-md bg-slate-900 px-2 py-0.5 text-xs font-semibold text-white">{d.kategoriya.nomi}</span>}
            {d.xavf ? (
              <span className={`rounded-md px-2 py-0.5 text-xs font-bold ${RISK[d.xavf].cls}`}>{RISK[d.xavf].label}</span>
            ) : (
              <span className="rounded-md bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-500">Ochiq ish yo'q</span>
            )}
          </div>
          {d.aliaslar.length > 1 && (
            <div className="flex flex-wrap gap-1.5" aria-label="Boshqa yozuvlari">
              {d.aliaslar.map((a) => (
                <span key={a.nom} className="rounded-full bg-slate-100 px-2 py-0.5 text-xs text-slate-600" title={`${a.soni} ta postda`}>
                  {a.nom}
                </span>
              ))}
            </div>
          )}
          <p className="text-sm text-slate-700">{d.xulosa}</p>
        </div>
        <AdminMenu d={d} onChanged={onChanged} />
      </div>

      <div className="flex flex-wrap items-center gap-2 border-t border-slate-100 pt-4">
        <Button onClick={checkAll} loading={busy === 'check'} disabled={sources.length === 0} title={`Bog'langan ${sources.length} ta manbaning oxirgi 10 posti`}>
          Barcha postlarni tekshirish
        </Button>
        {own && !own.kuzatuvda && (
          <Button variant="ikkinchi" onClick={addOwn} loading={busy === 'own'}>
            Brendning o'z akkauntini kuzatuvga qo'shish (@{own.username})
          </Button>
        )}
        {own?.kuzatuvda && (
          <Link to={`/manba/${own.manba_id}`} className="text-sm font-medium text-brand hover:underline">
            O'z akkaunti kuzatuvda: @{own.username} →
          </Link>
        )}
        {note && <span className="text-sm text-yashil">{note}</span>}
        {error && <span className="text-sm text-qizil">{error}</span>}
      </div>
    </Card>
  )
}

type AdminMode = 'merge' | 'split' | 'reject'

/** ⋯ menyu: birlashtirish, ajratish, "reklama beruvchi emas" (hammasi audit logga yoziladi). */
function AdminMenu({ d, onChanged }: { d: AdvertiserProfile; onChanged: () => void }) {
  const [open, setOpen] = useState(false)
  const [mode, setMode] = useState<AdminMode | null>(null)
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const close = (e: MouseEvent) => {
      if (!ref.current?.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [open])
  const item = (m: AdminMode, label: string, disabled = false) => (
    <button
      type="button"
      role="menuitem"
      disabled={disabled}
      onClick={() => {
        setMode(m)
        setOpen(false)
      }}
      className={`block w-full px-3 py-2 text-left text-sm hover:bg-slate-50 disabled:text-slate-300 ${m === 'reject' ? 'text-qizil' : 'text-slate-700'}`}
    >
      {label}
    </button>
  )
  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label="Boshqa amallar"
        onClick={() => setOpen(!open)}
        className="rounded-lg border border-slate-200 px-2.5 py-1 text-lg leading-none text-slate-500 hover:bg-slate-50 hover:text-slate-800"
      >
        ⋯
      </button>
      {open && (
        <div role="menu" className="absolute right-0 z-20 mt-1 w-64 overflow-hidden rounded-xl border border-slate-200 bg-white py-1 shadow-lg">
          {item('merge', 'Boshqa reklama beruvchiga birlashtirish')}
          {item('split', 'Nomlarni ajratish', d.aliaslar.length < 2)}
          {item('reject', 'Bu reklama beruvchi emas')}
        </div>
      )}
      {mode && <AdminDialog mode={mode} d={d} onClose={() => setMode(null)} onChanged={onChanged} />}
    </div>
  )
}

function AdminDialog({ mode, d, onClose, onChanged }: { mode: AdminMode; d: AdvertiserProfile; onClose: () => void; onChanged: () => void }) {
  const navigate = useNavigate()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [targets, setTargets] = useState<{ id: string; nomi: string }[]>([])
  const [target, setTarget] = useState('')
  const [picked, setPicked] = useState<string[]>([])
  useEffect(() => {
    if (mode !== 'merge') return
    let alive = true
    getNetwork()
      .then((n) => alive && setTargets(n.beruvchilar.filter((b) => b.id !== d.id).map((b) => ({ id: b.id, nomi: b.nomi }))))
      .catch(() => alive && setTargets([]))
    return () => {
      alive = false
    }
  }, [mode, d.id])

  async function run() {
    setBusy(true)
    setError(null)
    try {
      if (mode === 'merge') {
        await mergeAdvertisers(d.id, target)
        navigate(`/beruvchi/${encodeURIComponent(target)}`)
      } else if (mode === 'split') {
        const r = await splitAdvertiser(d.id, picked)
        navigate(`/beruvchi/${encodeURIComponent(r.id)}`)
      } else {
        await rejectAdvertiser(d.id, true)
        navigate('/beruvchilar')
      }
      onChanged()
      onClose()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  const title = mode === 'merge' ? 'Birlashtirish' : mode === 'split' ? 'Nomlarni ajratish' : 'Bu reklama beruvchi emas'
  return (
    <div role="dialog" aria-label={title} className="absolute right-0 z-30 mt-1 w-80 rounded-xl border border-slate-200 bg-white p-4 text-sm shadow-xl">
      <div className="flex items-center justify-between">
        <div className="font-semibold text-slate-900">{title}</div>
        <button type="button" onClick={onClose} aria-label="Yopish" className="text-slate-400 hover:text-slate-700">
          ✕
        </button>
      </div>
      {mode === 'merge' && (
        <>
          <p className="mt-1 text-xs text-slate-500">«{d.nomi}» ning barcha nomlari tanlangan reklama beruvchiga o'tadi.</p>
          <select value={target} onChange={(e) => setTarget(e.target.value)} className="mt-2 w-full rounded-lg border border-slate-300 px-2 py-1.5">
            <option value="">— qaysi biriga —</option>
            {targets.map((t) => (
              <option key={t.id} value={t.id}>
                {t.nomi}
              </option>
            ))}
          </select>
        </>
      )}
      {mode === 'split' && (
        <>
          <p className="mt-1 text-xs text-slate-500">Boshqa brend bo'lgan nomlarni belgilang: ular alohida reklama beruvchi bo'ladi.</p>
          <div className="mt-2 space-y-1">
            {d.aliaslar.map((a) => (
              <label key={a.nom} className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={picked.includes(a.nom)}
                  onChange={(e) => setPicked((p) => (e.target.checked ? [...p, a.nom] : p.filter((x) => x !== a.nom)))}
                />
                {a.nom} <span className="text-slate-400">({a.soni})</span>
              </label>
            ))}
          </div>
        </>
      )}
      {mode === 'reject' && (
        <p className="mt-1 text-xs text-slate-500">
          Oddiy so'z, telefon interfeysi yoki xato o'qilgan nom bo'lsa: uning nomlari postlardan olib tashlanadi. «Reklama beruvchilar»
          sahifasida qayta tiklanadi.
        </p>
      )}
      <p className="mt-2 text-xs text-slate-400">Amal audit logga yoziladi.</p>
      <div className="mt-3 flex items-center gap-2">
        <Button
          variant={mode === 'reject' ? 'ikkinchi' : 'asosiy'}
          onClick={run}
          loading={busy}
          disabled={(mode === 'merge' && !target) || (mode === 'split' && (picked.length === 0 || picked.length >= d.aliaslar.length))}
        >
          {mode === 'merge' ? 'Birlashtirish' : mode === 'split' ? 'Ajratish' : 'Tasdiqlash'}
        </Button>
        {error && <span className="text-xs text-qizil">{error}</span>}
      </div>
    </div>
  )
}

// ------------------------------------------------------------------ ko'rsatkichlar qatori

function Metrics({ d }: { d: AdvertiserProfile }) {
  const item = (label: string, value: ReactNode, empty: boolean) => (
    <div className="flex items-baseline gap-1.5">
      <span className="text-xs text-slate-500">{label}</span>
      <span className={empty ? 'text-sm text-slate-400' : 'text-base font-bold text-slate-900 tabular-nums'}>{value}</span>
    </div>
  )
  const chip = (n: number, label: string, cls: string) =>
    n > 0 ? (
      <span className={`rounded px-1.5 py-0.5 text-xs font-bold tabular-nums ${cls}`}>
        {n} {label}
      </span>
    ) : null
  const open = d.ochiq_qizil + d.ochiq_sariq + d.binafsha
  return (
    <div className="flex flex-wrap items-center gap-x-6 gap-y-2 rounded-2xl border border-slate-200 bg-white px-5 py-3 shadow-sm">
      {item('Blogerlar', d.blogerlar, d.blogerlar === 0)}
      {item('Postlar', d.postlar, d.postlar === 0)}
      {item('Belgisiz', d.belgisiz_foiz === null ? "ma'lumot yo'q" : `${d.belgisiz_foiz}%`, !d.belgisiz_foiz)}
      <div className="flex items-center gap-1.5">
        <span className="text-xs text-slate-500">Ochiq ishlar</span>
        {open === 0 ? (
          <span className="text-sm text-slate-400">yo'q</span>
        ) : (
          <span className="flex gap-1">
            {chip(d.ochiq_qizil, 'QIZIL', 'bg-qizil-bg text-qizil')}
            {chip(d.ochiq_sariq, 'SARIQ', 'bg-sariq-bg text-sariq')}
            {chip(d.binafsha, 'ehtimol', 'bg-purple-50 text-purple-800')}
          </span>
        )}
      </div>
      {d.tasdiqlangan > 0 && item('Tasdiqlangan', d.tasdiqlangan, false)}
      {item('Qamrov', d.qamrov ? shortNumber(d.qamrov) : "ma'lumot yo'q", !d.qamrov)}
    </div>
  )
}

// ------------------------------------------------------------------ postlar

function PostCard({ p, onOpened }: { p: AdvertiserPost; onOpened: () => void }) {
  const [broken, setBroken] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const navigate = useNavigate()
  const s = CARD[p.holat]

  async function open() {
    const reason = window.prompt('Ish ochish sababi (audit uchun):', p.belgi_bor === false ? 'Belgisiz reklama, homiylik ehtimoli' : '')
    if (reason === null || !p.hisobot) return
    setBusy(true)
    setError(null)
    try {
      const r = await openCase(p.hisobot, reason)
      onOpened()
      navigate(`/kuzatuv/${r.id}`)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  const cover = (
    <div className={`relative overflow-hidden bg-slate-200 ${p.video ? 'aspect-[4/5]' : 'aspect-square'}`}>
      {p.muqova && !broken ? (
        <img src={p.muqova} alt="" loading="lazy" onError={() => setBroken(true)} className="size-full object-cover" />
      ) : (
        <span className="flex size-full items-center justify-center text-xs text-slate-400">muqova yo'q</span>
      )}
      <span className={`absolute top-1.5 right-1.5 rounded px-1.5 py-0.5 text-[10px] font-bold tracking-wide ${s.cls}`}>{s.label}</span>
      <span className="absolute top-1.5 left-1.5 inline-flex items-center gap-1 rounded bg-slate-900/60 px-1.5 py-0.5 text-[10px] font-semibold text-white">
        <PlatformIcon platform={p.platforma as Platform} className="size-3" />
        {p.video ? '▶' : ''}
      </span>
      {p.belgi_bor === false && <span className="absolute right-1.5 bottom-1.5 rounded bg-qizil px-1.5 py-0.5 text-[10px] font-bold text-white">belgisiz</span>}
      {p.qamrov != null && p.qamrov > 0 && (
        <span className="absolute bottom-1.5 left-1.5 rounded bg-slate-900/60 px-1.5 text-[11px] font-semibold text-white tabular-nums">
          {shortNumber(p.qamrov)} ko'rish
        </span>
      )}
    </div>
  )
  return (
    <li className="flex flex-col overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
      {p.ochish ? (
        <Link to={p.ochish} className="block hover:opacity-90" title="Natijani ochish">
          {cover}
        </Link>
      ) : (
        cover
      )}
      <div className="flex flex-1 flex-col gap-1.5 p-2.5 text-xs">
        <div className="flex items-center justify-between gap-2 text-slate-500">
          <span className="truncate">@{p.kanal}</span>
          <span className="shrink-0">{p.sana ? time(p.sana).split(',')[0] : '—'}</span>
        </div>
        {p.topilma && (
          <div className="line-clamp-2 text-slate-800" title={p.topilma.nomi}>
            <span className={`mr-1 font-bold ${p.topilma.daraja === 'QIZIL' ? 'text-qizil' : 'text-sariq'}`}>
              {p.topilma.moddalar.map((m) => `${m}-m.`).join(', ')}
            </span>
            {p.topilma.nomi}
          </div>
        )}
        {p.sabab && <div className="text-slate-500">{p.sabab}</div>}
        {p.ish_ochish && (
          <button
            type="button"
            onClick={open}
            disabled={busy}
            className="mt-auto self-start rounded-md border border-slate-300 px-2 py-0.5 font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            {busy ? 'Ochilmoqda…' : 'Ish ochish'}
          </button>
        )}
        {error && <div className="text-qizil">{error}</div>}
      </div>
    </li>
  )
}

// ------------------------------------------------------------------ blogerlar va kichik tarmoq

function Sources({ d }: { d: AdvertiserProfile }) {
  return (
    <Card className="p-0! sm:p-0!">
      <div className="px-5 pt-4">
        <SectionTitle>Blogerlar va kanallar ({d.boglanishlar.length})</SectionTitle>
      </div>
      {d.boglanishlar.length === 0 ? (
        <p className="px-5 py-4 text-sm text-slate-500">Bog'langan manba yo'q.</p>
      ) : (
        <ul className="mt-2 divide-y divide-slate-100">
          {d.boglanishlar.map((e) => (
            <SourceRow key={e.manba} e={e} />
          ))}
        </ul>
      )}
    </Card>
  )
}

function SourceRow({ e }: { e: AdvertiserEdge }) {
  const [broken, setBroken] = useState(false)
  return (
    <li>
      <Link to={`/manba/${e.manba_id}`} className="flex items-center gap-3 px-5 py-3 hover:bg-slate-50">
        <span className="relative size-10 shrink-0 overflow-hidden rounded-full bg-slate-200">
          {e.avatar && !broken ? (
            <img src={e.avatar} alt="" onError={() => setBroken(true)} className="size-full object-cover" />
          ) : (
            <span className="flex size-full items-center justify-center text-sm font-bold text-slate-400">{e.username.slice(0, 1).toUpperCase()}</span>
          )}
        </span>
        <span className="min-w-0 flex-1">
          <span className="flex items-center gap-1.5">
            <PlatformIcon platform={e.platforma as Platform} className="size-3.5 shrink-0 text-slate-400" />
            <span className="min-w-0 truncate text-sm font-semibold text-slate-900">@{e.username}</span>
            <span className={`shrink-0 rounded-full px-1.5 py-px text-[10px] ring-1 ${RELATION_CLS[e.munosabat] ?? RELATION_CLS.noaniq}`}>{e.munosabat}</span>
          </span>
          <span className="block text-xs text-slate-500">
            {e.obunachilar ? `${shortNumber(e.obunachilar)} obunachi · ` : ''}
            {e.postlar} post{e.belgisiz_foiz !== null ? ` · ${e.belgisiz_foiz}% belgisiz` : ''}
          </span>
        </span>
      </Link>
    </li>
  )
}

const MINI_COLOR: Record<string, string> = { qizil: '#c62828', sariq: '#d99a00', binafsha: '#9333ea', kulrang: '#94a3b8' }

/** Bitta markaz (reklama beruvchi) va uning manbalari; bosilsa Beruvchilar grafi shu tugun tanlangan holda ochiladi. */
function MiniNetwork({ d }: { d: AdvertiserProfile }) {
  const navigate = useNavigate()
  const n = d.boglanishlar.length
  if (n === 0) return null
  const W = 300
  const one = n === 1
  const H = one ? 86 : n === 2 ? 110 : 200 // height follows the number of sources: no empty card
  const center = one ? { x: 80, y: 32 } : n === 2 ? { x: W / 2, y: 40 } : { x: W / 2, y: H / 2 - 10 }
  const pts = d.boglanishlar.map((e, i) => {
    const a = (2 * Math.PI * i) / n - Math.PI / 2
    if (one) return { e, x: 220, y: center.y }
    if (n === 2) return { e, x: i === 0 ? 50 : 250, y: center.y }
    return { e, x: center.x + 105 * Math.cos(a), y: center.y + 62 * Math.sin(a) }
  })
  return (
    <Card className="p-0! sm:p-0!">
      <button
        type="button"
        onClick={() => navigate(`/beruvchilar?tanlov=${encodeURIComponent(d.id)}`)}
        className="block w-full rounded-2xl p-4 text-left hover:bg-slate-50"
        title="Beruvchilar grafida shu tugun tanlangan holda ochish"
      >
        <div className="flex items-center justify-between">
          <SectionTitle>Tarmoq</SectionTitle>
          <span className="text-xs font-medium text-brand">Grafda ochish →</span>
        </div>
        <svg viewBox={`0 0 ${W} ${H}`} className="mt-1 h-auto w-full" role="img" aria-label={`${d.nomi} tarmog'i`}>
          {pts.map(({ e, x, y }) => (
            <line
              key={e.manba}
              x1={center.x}
              y1={center.y}
              x2={x}
              y2={y}
              stroke={MINI_COLOR[e.holat]}
              strokeOpacity={0.7}
              strokeWidth={Math.min(8, 1.5 + e.postlar)}
              strokeDasharray={e.holat === 'binafsha' ? '5 4' : undefined}
              strokeLinecap="round"
            />
          ))}
          {pts.map(({ e, x, y }) => (
            <g key={`n-${e.manba}`}>
              <circle cx={x} cy={y} r={7} fill={MINI_COLOR[e.holat]} stroke="#fff" strokeWidth={2} />
              <text x={x} y={y + 20} textAnchor="middle" fontSize={10} fill="#475569">
                @{e.username.length > 16 ? `${e.username.slice(0, 15)}…` : e.username}
              </text>
            </g>
          ))}
          <circle cx={center.x} cy={center.y} r={14} fill={d.xavf ? MINI_COLOR[d.xavf] : MINI_COLOR.kulrang} stroke="#fff" strokeWidth={2} />
          <text x={center.x} y={center.y + 30} textAnchor="middle" fontSize={11} fontWeight={600} fill="#0f172a">
            {d.nomi.length > 20 ? `${d.nomi.slice(0, 19)}…` : d.nomi}
          </text>
        </svg>
      </button>
    </Card>
  )
}

// ------------------------------------------------------------------ kreativlar va vaqt chizig'i

function Creatives({ d }: { d: AdvertiserProfile }) {
  if (d.kreativlar.length === 0)
    return (
      <p className="rounded-xl bg-slate-100 px-4 py-2.5 text-sm text-slate-500">
        Takrorlangan kreativ topilmadi{d.kreativlar_jami ? ` (${d.kreativlar_jami} ta kreativ, har biri bitta joyda)` : ''}.
      </p>
    )
  return (
    <section className="space-y-3" aria-label="Kreativlar">
      <SectionTitle>Takrorlangan kreativlar ({d.kreativlar.length})</SectionTitle>
      <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {d.kreativlar.map((k) => (
          <li key={k.id}>
            <Link to={`/kreativ/${encodeURIComponent(k.id)}`} className="flex gap-3 rounded-xl border border-slate-200 bg-white p-3 shadow-sm hover:bg-slate-50">
              <img src={k.muqova} alt="" loading="lazy" className="h-24 w-16 shrink-0 rounded-lg bg-slate-200 object-cover" />
              <div className="min-w-0 text-xs text-slate-600">
                <div className="font-mono text-sm font-semibold text-slate-900">{k.id}</div>
                <div>
                  {k.soni} joylashuv · {k.blogerlar.length} bloger{k.davomiylik_s ? ` · ${Math.round(k.davomiylik_s)} s` : ''}
                </div>
                <div className="truncate">{k.blogerlar.map((b) => `@${b}`).join(', ')}</div>
                <div>Qamrov: {k.jami_qamrov ? shortNumber(k.jami_qamrov) : "ma'lumot yo'q"}</div>
                <div>
                  {k.birinchi ? time(k.birinchi).split(',')[0] : '—'} – {k.oxirgi ? time(k.oxirgi).split(',')[0] : '—'}
                </div>
              </div>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  )
}

/** Kamida 3 hafta bo'lsa ixcham sparkline (haftalar bo'yicha postlar, ochiq ishlar rangli), aks holda faqat sanalar. */
function Timeline({ d }: { d: AdvertiserProfile }) {
  const dates = (
    <span>
      Birinchi ko'rilgan: <b className="font-medium text-slate-700">{d.birinchi ? time(d.birinchi) : "ma'lumot yo'q"}</b> · oxirgi ko'rilgan:{' '}
      <b className="font-medium text-slate-700">{d.oxirgi ? time(d.oxirgi) : "ma'lumot yo'q"}</b>
    </span>
  )
  if (d.haftalar.length < 3) return <p className="text-sm text-slate-500">{dates}</p>
  const max = Math.max(1, ...d.haftalar.map((w) => w.postlar))
  const bw = 18
  const gap = 6
  const H = 48
  return (
    <Card>
      <div className="flex flex-wrap items-end justify-between gap-2">
        <SectionTitle>Vaqt chizig'i (haftalar bo'yicha)</SectionTitle>
        <span className="text-xs text-slate-500">{dates}</span>
      </div>
      <svg viewBox={`0 0 ${d.haftalar.length * (bw + gap)} ${H + 16}`} className="mt-3 h-20 max-w-full" role="img" aria-label="Haftalik postlar">
        {d.haftalar.map((w, i) => {
          const h = (w.postlar / max) * H
          const o = (w.ochiq / max) * H
          return (
            <g key={w.hafta}>
              <title>{`${w.boshlanish} haftasi: ${w.postlar} post, ${w.ochiq} ochiq ish`}</title>
              <rect x={i * (bw + gap)} y={H - h} width={bw} height={h} rx={3} fill="#cbd5e1" />
              {o > 0 && <rect x={i * (bw + gap)} y={H - o} width={bw} height={o} rx={3} fill="#c62828" />}
              <text x={i * (bw + gap) + bw / 2} y={H + 12} textAnchor="middle" fontSize={8} fill="#64748b">
                {w.boshlanish.slice(5)}
              </text>
            </g>
          )
        })}
      </svg>
    </Card>
  )
}
