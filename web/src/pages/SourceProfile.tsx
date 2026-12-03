// Manba profili (#/manba/<id>): akkauntning o'zi (avatar, ism, raqamlar, bio) va biz unda topgan narsalar
// (tekshirilgan postlar, ochiq ishlar, brendlar, audit). O'z dizayn tizimimizda; platforma logotipi va brend
// elementlari ishlatilmaydi. Taqdimot rejimida ism, @username va avatar yashiriladi.
import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { PlatformIcon } from '../components/Platform'
import { Button, Card, ErrorBlock, Loading, SectionTitle } from '../components/ui'
import { startBulk } from '../lib/bulkCheck'
import { relativeTime, shortNumber, time } from '../lib/format'
import { PLATFORM, updateSource } from '../lib/monitoring'
import { usePresentation } from '../lib/presentation'
import { getProfile, type PostState, type ProfilePost, type SourceProfile } from '../lib/profile'

const STATE: Record<PostState, { label: string; cls: string }> = {
  qizil: { label: 'QIZIL', cls: 'bg-qizil text-white' },
  sariq: { label: 'SARIQ', cls: 'bg-sariq text-white' },
  ehtimol: { label: 'EHTIMOL', cls: 'bg-purple-700 text-white' },
  oddiy: { label: '✓ tekshirilgan', cls: 'bg-white/90 text-slate-700' },
  tekshirilmagan: { label: 'tekshirilmagan', cls: 'bg-slate-900/60 text-white' },
}

type Tab = 'postlar' | 'ochiq' | 'brendlar' | 'tarix'
type Filter = 'hammasi' | 'reklama' | 'ochiq'

export function SourceProfilePage() {
  const { id = '' } = useParams()
  return <ProfileView key={id} id={id} />
}

function ProfileView({ id }: { id: string }) {
  const [d, setD] = useState<SourceProfile | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [tab, setTab] = useState<Tab>('postlar')
  const [filter, setFilter] = useState<Filter>('hammasi')
  const hidden = usePresentation() // .env TAQDIMOT=1 (no switch in the UI)

  const load = (refresh = false) =>
    getProfile(id, refresh)
      .then(setD)
      .catch((e) => setError(e instanceof Error ? e.message : String(e)))

  useEffect(() => {
    load()
  }, [id]) // eslint-disable-line react-hooks/exhaustive-deps

  if (error) return <ErrorBlock title="Profil ochilmadi">{error}</ErrorBlock>
  if (!d) return <Loading />
  const p = d.profil
  const posts = d.postlar.filter((x) =>
    filter === 'hammasi' ? true : filter === 'ochiq' ? x.ochiq : x.tur === 'reklama' || x.tur === 'yashirin_reklama_ehtimoli',
  )
  const tall = d.postlar.filter((x) => x.video).length >= d.postlar.length / 2

  return (
    <div className="mx-auto max-w-4xl space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Link to="/manbalar" className="inline-flex items-center gap-1 text-sm font-medium text-slate-600 hover:text-slate-900">
          ← Manbalar
        </Link>
      </div>

      <Header d={d} hidden={hidden} onChanged={() => load()} />

      <div role="tablist" className="flex gap-1 border-b border-slate-200">
        {(
          [
            ['postlar', `Postlar (${d.postlar.length})`],
            ['ochiq', `Ochiq ishlar (${d.ochiq_ishlar.length})`],
            ['brendlar', `Brendlar (${d.brendlar.length})`],
            ['tarix', 'Tarix'],
          ] as const
        ).map(([k, label]) => (
          <button
            key={k}
            type="button"
            role="tab"
            aria-selected={tab === k}
            onClick={() => setTab(k)}
            className={`-mb-px border-b-2 px-3 py-2 text-sm font-medium ${
              tab === k ? 'border-brand text-brand' : 'border-transparent text-slate-500 hover:text-slate-800'
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {tab === 'postlar' && (
        <div className="space-y-3">
          <div className="flex flex-wrap gap-2 text-sm" role="group" aria-label="Filtr">
            {(
              [
                ['hammasi', 'Hammasi'],
                ['reklama', 'Reklama'],
                ['ochiq', 'Ochiq ishlar'],
              ] as const
            ).map(([k, label]) => (
              <button
                key={k}
                type="button"
                aria-pressed={filter === k}
                onClick={() => setFilter(k)}
                className={`rounded-full border px-3 py-1 ${filter === k ? 'border-brand bg-brand-bg text-brand' : 'border-slate-200 bg-white text-slate-600'}`}
              >
                {label}
              </button>
            ))}
          </div>
          {posts.length === 0 ? (
            <p className="text-sm text-slate-500">Bu filtr bo'yicha post yo'q.</p>
          ) : (
            <ul className="grid grid-cols-3 gap-1 sm:gap-2">
              {posts.map((x) => (
                <PostTile key={x.post_id} x={x} tall={tall} />
              ))}
            </ul>
          )}
          {d.xato && (
            <p className="text-xs text-slate-500">
              Platforma ma'lumoti yangilanmadi ({d.xato}); ko'rsatilgani oxirgi saqlangan ma'lumot va bizning tekshiruvlar.
            </p>
          )}
        </div>
      )}

      {tab === 'ochiq' && (
        <Card className="p-0! sm:p-0!">
          {d.ochiq_ishlar.length === 0 ? (
            <p className="p-5 text-sm text-slate-500">Ochiq ish yo'q.</p>
          ) : (
            <ul className="divide-y divide-slate-100">
              {d.ochiq_ishlar.map((q) => (
                <li key={q.id}>
                  <Link to={`/kuzatuv/${q.id}`} className="flex items-center gap-3 px-5 py-3 text-sm hover:bg-slate-50">
                    <span
                      className={`w-24 shrink-0 rounded px-1.5 py-0.5 text-center text-xs font-bold ${
                        q.toifa === 'yashirin_reklama_ehtimoli'
                          ? 'bg-purple-700 text-white'
                          : q.daraja === 'QIZIL'
                            ? 'bg-qizil text-white'
                            : 'bg-sariq text-white'
                      }`}
                    >
                      {q.toifa === 'yashirin_reklama_ehtimoli' ? 'EHTIMOL' : q.daraja}
                    </span>
                    <span className="min-w-0 flex-1 truncate font-medium text-slate-800">{q.sarlavha}</span>
                    <span className="shrink-0 text-xs text-slate-500">{relativeTime(q.yaratilgan)}</span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Card>
      )}

      {tab === 'brendlar' && (
        <Card>
          <SectionTitle>Postlarda aniqlangan brendlar</SectionTitle>
          {d.brendlar.length === 0 ? (
            <p className="mt-2 text-sm text-slate-500">
              Hali brend aniqlanmagan{p.turi === 'brend' ? " (brend akkauntining o'z mahsuloti sanalmaydi)" : ''}.
            </p>
          ) : (
            <table className="mt-3 w-full text-sm">
              <thead className="text-xs text-slate-500 uppercase">
                <tr className="border-b border-slate-200">
                  <th className="py-1.5 text-left font-semibold">Brend</th>
                  <th className="py-1.5 text-right font-semibold">Postlar</th>
                  <th className="py-1.5 text-right font-semibold">Oxirgi</th>
                  <th className="py-1.5 text-right font-semibold">Reklama belgisi</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {d.brendlar.map((b) => (
                  <tr key={b.brend}>
                    <td className="py-1.5 font-medium text-slate-800">
                      {b.beruvchi ? (
                        <Link to={`/beruvchi/${encodeURIComponent(b.beruvchi)}`} className="hover:text-brand hover:underline">
                          {b.brend}
                        </Link>
                      ) : (
                        b.brend
                      )}
                    </td>
                    <td className="py-1.5 text-right tabular-nums">{b.postlar}</td>
                    <td className="py-1.5 text-right text-slate-500">{b.oxirgi ? relativeTime(b.oxirgi) : '—'}</td>
                    <td className="py-1.5 text-right text-xs">
                      {b.belgi.bor > 0 && <span className="text-yashil">bor {b.belgi.bor} </span>}
                      {b.belgi.yoq > 0 && <span className="font-semibold text-qizil">yo'q {b.belgi.yoq} </span>}
                      {b.belgi.nomalum > 0 && <span className="text-slate-400">noma'lum {b.belgi.nomalum}</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <p className="mt-3 text-xs text-slate-400">
            Bir brend bir necha postda takrorlansa, native integratsiya tekshiruvida «f» belgisi shu ro'yxatdan olinadi
            {d.brendlar.some((b) => b.beruvchi) ? " (reklama beruvchilar tarmog'i: brendning barcha yozuvlari birlashtirilgan)" : ''}.
          </p>
        </Card>
      )}

      {tab === 'tarix' && (
        <Card className="p-0! sm:p-0!">
          {d.tarix.length === 0 ? (
            <p className="p-5 text-sm text-slate-500">Audit yozuvi yo'q.</p>
          ) : (
            <ul className="divide-y divide-slate-100 text-sm">
              {d.tarix.map((h, i) => (
                <li key={i} className="flex flex-wrap gap-x-3 px-5 py-2.5">
                  <span className="w-36 shrink-0 text-xs text-slate-500">{time(h.vaqt)}</span>
                  <span className="font-medium text-slate-800">{h.amal}</span>
                  <span className="text-slate-500">{h.kim}</span>
                  <span className="min-w-0 flex-1 truncate text-right text-xs text-slate-400">{h.manba}</span>
                </li>
              ))}
            </ul>
          )}
        </Card>
      )}
    </div>
  )
}

function Header({ d, hidden, onChanged }: { d: SourceProfile; hidden: boolean; onChanged: () => void }) {
  const navigate = useNavigate()
  const p = d.profil
  const k = d.korsatkichlar
  const [n, setN] = useState(10)
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const active = d.manba.faol

  async function check() {
    setBusy('check')
    setError(null)
    try {
      const job = await startBulk([d.manba.id], { rejim: 'n', n: n as 5 | 10 })
      navigate(`/tekshiruv/${job.id}`)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
      setBusy(null)
    }
  }

  async function toggle() {
    setBusy('toggle')
    setError(null)
    try {
      await updateSource(d.manba.id, { faol: !active })
      onChanged()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(null)
    }
  }

  const counts: [string, number | null][] =
    p.platforma === 'instagram'
      ? [
          ['Postlar', p.postlar],
          ['Obunachilar', p.obunachilar],
          ['Kuzatadi', p.kuzatadi],
        ]
      : [
          ['Postlar', p.postlar],
          ['Obunachilar', p.obunachilar],
        ]

  return (
    <Card className="space-y-5">
      <div className="flex flex-wrap items-start gap-5 sm:gap-8">
        <div className="relative size-24 shrink-0 overflow-hidden rounded-full bg-slate-200 ring-2 ring-slate-100 sm:size-32">
          {p.avatar ? (
            <img src={p.avatar} alt="" className={`size-full object-cover ${hidden ? 'scale-110 blur-lg' : ''}`} />
          ) : (
            <span className="flex size-full items-center justify-center text-3xl font-bold text-slate-400">
              {hidden ? '•' : (p.nomi || p.username).slice(0, 1).toUpperCase()}
            </span>
          )}
        </div>
        <div className="min-w-0 flex-1 basis-64 space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-xl font-bold text-slate-900">{hidden ? 'Manba' : p.nomi}</h1>
            {p.tasdiqlangan_akkaunt && !hidden && (
              <span className="rounded-full bg-brand px-1.5 text-xs font-bold text-white" title="Tasdiqlangan akkaunt">
                ✓
              </span>
            )}
            <span className="inline-flex items-center gap-1 rounded-md bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-600">
              <PlatformIcon platform={p.platforma} className="size-3.5" />
              {PLATFORM[p.platforma]}
            </span>
            <span className="rounded-md bg-slate-900 px-2 py-0.5 text-xs font-semibold text-white">
              {p.turi === 'brend' ? 'Brend' : p.turi === 'ommaviy_kanal' ? 'Ommaviy kanal' : 'Bloger'}
            </span>
            {!active && <span className="rounded-md bg-slate-100 px-2 py-0.5 text-xs text-slate-500">kuzatilmaydi</span>}
          </div>
          <div className="text-sm text-slate-500">{hidden ? '@••••••' : `@${p.username}`}</div>
          <dl className="flex gap-6">
            {counts.map(([label, v]) => (
              <div key={label}>
                <dt className="text-xs text-slate-500">{label}</dt>
                <dd className="text-lg font-bold text-slate-900 tabular-nums">{v != null ? shortNumber(v) : '—'}</dd>
              </div>
            ))}
          </dl>
          {p.bio && <p className="text-sm whitespace-pre-line text-slate-700">{p.bio}</p>}
          {p.website && !hidden && (
            <a href={p.website} target="_blank" rel="noreferrer" className="text-sm font-medium break-all text-brand hover:underline">
              {p.website.replace(/^https?:\/\//, '')}
            </a>
          )}
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 border-t border-slate-100 pt-4 sm:grid-cols-4">
        <Metric label="Tekshirilgan postlar" value={k.tekshirilgan_postlar} />
        <div>
          <div className="text-xs text-slate-500">Ochiq ishlar</div>
          <div className="mt-0.5 flex flex-wrap gap-1.5 text-sm font-bold tabular-nums">
            <span className="rounded bg-qizil-bg px-1.5 text-qizil">{k.ochiq_qizil} QIZIL</span>
            <span className="rounded bg-sariq-bg px-1.5 text-sariq">{k.ochiq_sariq} SARIQ</span>
            <span className="rounded bg-purple-50 px-1.5 text-purple-800">{k.ehtimol} ehtimol</span>
          </div>
        </div>
        <Metric label="Tasdiqlangan qoidabuzarlik" value={k.tasdiqlangan} />
        <div>
          <div className="text-xs text-slate-500">Oxirgi tekshiruv</div>
          <div className="mt-0.5 text-sm font-medium text-slate-800">{k.oxirgi_tekshiruv ? relativeTime(k.oxirgi_tekshiruv) : '—'}</div>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2 border-t border-slate-100 pt-4">
        <select value={n} onChange={(e) => setN(Number(e.target.value))} aria-label="Nechta post" className="rounded-lg border border-slate-300 bg-white px-2 py-2 text-sm">
          <option value={5}>5</option>
          <option value={10}>10</option>
        </select>
        <Button onClick={check} loading={busy === 'check'}>
          Oxirgi {n} postni tekshirish
        </Button>
        <Button variant="ikkinchi" onClick={toggle} loading={busy === 'toggle'}>
          {active ? "Kuzatuvni to'xtatish" : 'Kuzatuvni yoqish'}
        </Button>
        {p.havola && !hidden && (
          <a href={p.havola} target="_blank" rel="noreferrer" className="ml-auto text-sm font-medium text-brand hover:underline">
            Asl profilni ochish ↗
          </a>
        )}
      </div>
      {error && <p className="text-sm text-qizil">{error}</p>}
      <p className="text-xs text-slate-400">
        {d.xato
          ? `Platforma ma'lumoti yangilanmadi (${/limit|kod 4\b|\(#4\)/.test(d.xato) ? 'Instagram API so\'rovlar limiti' : d.xato})${
              d.yangilangan ? `: oxirgi saqlangani ${relativeTime(d.yangilangan)}` : ': hali olinmagan, faqat bizning tekshiruvlar'
            }`
          : d.yangilangan
            ? `Platforma ma'lumoti: ${relativeTime(d.yangilangan)} (6 soat keshlanadi)`
            : ''}
      </p>
    </Card>
  )
}

function Metric({ label, value }: { label: string; value: number }) {
  return (
    <div>
      <div className="text-xs text-slate-500">{label}</div>
      <div className="mt-0.5 text-lg font-bold text-slate-900 tabular-nums">{value}</div>
    </div>
  )
}

function PostTile({ x, tall }: { x: ProfilePost; tall: boolean }) {
  const [broken, setBroken] = useState(false)
  const s = STATE[x.holat]
  const body = (
    <div className={`relative overflow-hidden bg-slate-200 ${tall ? 'aspect-[9/16]' : 'aspect-square'}`}>
      {x.muqova && !broken ? (
        <img src={x.muqova} alt="" loading="lazy" onError={() => setBroken(true)} className="size-full object-cover" />
      ) : (
        <span className="flex size-full items-center justify-center text-xs text-slate-400">muqova yo'q</span>
      )}
      <span className={`absolute top-1.5 right-1.5 rounded px-1.5 py-0.5 text-[10px] font-bold tracking-wide ${s.cls}`}>
        {x.tasdiqlangan ? `${s.label} · tasdiqlangan` : s.label}
      </span>
      {x.video && (
        <span className="absolute top-1.5 left-1.5 rounded bg-slate-900/60 px-1 text-[10px] font-semibold text-white" title="Video / reels">
          ▶
        </span>
      )}
      {x.korishlar != null && (
        <span className="absolute bottom-1.5 left-1.5 rounded bg-slate-900/60 px-1.5 text-[11px] font-semibold text-white tabular-nums">
          ▶ {shortNumber(x.korishlar)}
        </span>
      )}
    </div>
  )
  return (
    <li>
      {x.ochish ? (
        <Link to={x.ochish} className="block hover:opacity-90" title={x.sana ? time(x.sana) : undefined}>
          {body}
        </Link>
      ) : x.havola ? (
        <a href={x.havola} target="_blank" rel="noreferrer" className="block hover:opacity-90" title="Tekshirilmagan: asl postni ochish">
          {body}
        </a>
      ) : (
        body
      )}
    </li>
  )
}
