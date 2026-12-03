// Reklama beruvchilar (TARMOQ=1): jadval, reklama beruvchi <-> bloger grafi (kutubxonasiz SVG), qo'lda birlashtirish.
import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router'
import { Button, Card, EmptyState, ErrorBlock, Loading, PageHeader, SectionTitle, Stat } from '../components/ui'
import { relativeTime, shortNumber } from '../lib/format'
import {
  EDGE_COLOR,
  EDGE_LABEL,
  getNetwork,
  mergeAdvertisers,
  rejectAdvertiser,
  sourcePageId,
  type Network,
  type NetworkEdge,
} from '../lib/network'

export function AdvertisersPage() {
  const [net, setNet] = useState<Network | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [tick, setTick] = useState(0)

  useEffect(() => {
    let alive = true
    getNetwork()
      .then((n) => alive && setNet(n))
      .catch((e) => alive && setError(e instanceof Error ? e.message : String(e)))
    return () => {
      alive = false
    }
  }, [tick])

  return (
    <div className="space-y-6">
      <PageHeader
        title="Reklama beruvchilar"
        description="Qaysi brend qaysi bloger va kanallar orqali reklama qilmoqda: postlar, belgisiz postlar, ochiq ishlar va qamrov."
      />
      {error && <ErrorBlock>{error}</ErrorBlock>}
      {!net && !error && <Loading />}
      {net && net.beruvchilar.length === 0 && (
        <EmptyState title="Reklama beruvchi hali aniqlanmagan">Tahlil qilingan reklama postlari paydo bo'lgach shu yerda ko'rinadi.</EmptyState>
      )}
      {net && net.beruvchilar.length > 0 && (
        <>
          <Totals net={net} />
          <AdvertiserTable net={net} />
          <NetworkGraph net={net} />
          <MergeForm net={net} onDone={() => setTick((t) => t + 1)} />
          <Rejected net={net} onDone={() => setTick((t) => t + 1)} />
        </>
      )}
    </div>
  )
}

/** Tarmoq bo'yicha jami: har post bir marta sanaladi (bitta post ikki reklama beruvchiga bog'lansa ham). */
function Totals({ net }: { net: Network }) {
  const j = net.jami
  return (
    <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
      <Stat label="Reklama beruvchilar" value={j.beruvchilar} note={`${j.manbalar} ta manba`} />
      <Stat label="Postlar" value={j.postlar} note={`${j.belgisiz} tasi belgisiz`} />
      <Stat label="Ochiq ishlar" value={j.ochiq_qizil + j.ochiq_sariq + j.binafsha} note={`${j.ochiq_qizil} QIZIL · ${j.ochiq_sariq} SARIQ · ${j.binafsha} ehtimol`} />
      <Stat label="Tasdiqlangan" value={j.tasdiqlangan} />
      <Stat label="Jami qamrov" value={j.qamrov ? shortNumber(j.qamrov) : '—'} note="har post bir marta" />
    </div>
  )
}

function Rejected({ net, onDone }: { net: Network; onDone: () => void }) {
  const [error, setError] = useState<string | null>(null)
  if (net.rad_etilganlar.length === 0) return null
  async function restore(id: string) {
    setError(null)
    try {
      await rejectAdvertiser(id, false)
      onDone()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    }
  }
  return (
    <Card>
      <SectionTitle>Reklama beruvchi emas deb belgilanganlar</SectionTitle>
      <ul className="mt-2 divide-y divide-slate-100 text-sm">
        {net.rad_etilganlar.map((r) => (
          <li key={r.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2">
            <span className="font-medium text-slate-700">{r.kalitlar.join(', ')}</span>
            <span className="text-xs text-slate-400">
              {r.kim ?? ''}
              {r.vaqt ? ` · ${relativeTime(r.vaqt)}` : ''}
            </span>
            <button type="button" onClick={() => restore(r.id)} className="ml-auto text-xs font-medium text-brand hover:underline">
              Qayta tiklash
            </button>
          </li>
        ))}
      </ul>
      {error && <p className="mt-2 text-sm text-qizil">{error}</p>}
    </Card>
  )
}

function AdvertiserTable({ net }: { net: Network }) {
  return (
    <Card className="p-0! sm:p-0!">
      <div className="overflow-x-auto">
        <table className="w-full min-w-[760px] text-sm">
          <thead className="bg-slate-50 text-xs text-slate-500 uppercase">
            <tr>
              <th className="px-4 py-2 text-left font-semibold">Reklama beruvchi</th>
              <th className="px-2 py-2 text-right font-semibold">Blogerlar</th>
              <th className="px-2 py-2 text-right font-semibold">Postlar</th>
              <th className="px-2 py-2 text-right font-semibold">Belgisiz</th>
              <th className="px-2 py-2 text-right font-semibold" title="Ochiq QIZIL / SARIQ / yashirin reklama ehtimoli">
                Ochiq ishlar
              </th>
              <th className="px-2 py-2 text-right font-semibold">Tasdiqlangan</th>
              <th className="px-4 py-2 text-right font-semibold">Jami qamrov</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {net.beruvchilar.map((r) => (
              <tr key={r.id} className="hover:bg-slate-50">
                <td className="px-4 py-2">
                  <Link to={`/beruvchi/${encodeURIComponent(r.id)}`} className="font-semibold text-slate-900 hover:text-brand hover:underline">
                    {r.nomi}
                  </Link>
                  {r.aliaslar.length > 1 && (
                    <div className="truncate text-xs text-slate-400" title={r.aliaslar.map((a) => a.nom).join(', ')}>
                      {r.aliaslar.length} ta nom: {r.aliaslar.map((a) => a.nom).join(', ')}
                    </div>
                  )}
                </td>
                <td className="px-2 py-2 text-right tabular-nums">{r.blogerlar}</td>
                <td className="px-2 py-2 text-right tabular-nums">{r.postlar}</td>
                <td className="px-2 py-2 text-right tabular-nums">{r.belgisiz_foiz === null ? '—' : `${r.belgisiz_foiz}%`}</td>
                <td className="px-2 py-2 text-right whitespace-nowrap tabular-nums">
                  <Count n={r.ochiq_qizil} className="text-qizil" />
                  <span className="text-slate-300"> / </span>
                  <Count n={r.ochiq_sariq} className="text-sariq" />
                  <span className="text-slate-300"> / </span>
                  <Count n={r.binafsha} className="text-purple-700" />
                </td>
                <td className="px-2 py-2 text-right tabular-nums">{r.tasdiqlangan}</td>
                <td className="px-4 py-2 text-right tabular-nums">{r.qamrov ? shortNumber(r.qamrov) : '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  )
}

function Count({ n, className }: { n: number; className: string }) {
  return <span className={n > 0 ? `font-semibold ${className}` : 'text-slate-400'}>{n}</span>
}

const ROW = 30
const PAD = 16

/** Ikki ustunli graf: chapda reklama beruvchilar, o'ngda manbalar. Chiziq qalinligi = postlar, rangi = holat.
 *  Tugun bosilsa, uning bog'lanishlari ajralib ko'rinadi (qolganlari xiralashadi). */
function NetworkGraph({ net }: { net: Network }) {
  const [focus, setFocus] = useState<string | null>(null)
  const left = net.beruvchilar
  const right = useMemo(() => {
    // o'ng ustun chapdagi tartibga yaqin: chiziqlar kamroq kesishadi
    const order = new Map(left.map((b, i) => [b.id, i]))
    const pos = new Map<string, number[]>()
    for (const e of net.boglanishlar) pos.set(e.manba, [...(pos.get(e.manba) ?? []), order.get(e.beruvchi) ?? 0])
    return [...pos.keys()].sort((a, b) => avg(pos.get(a)!) - avg(pos.get(b)!) || a.localeCompare(b))
  }, [net, left])
  const height = Math.max(left.length, right.length) * ROW + PAD * 2
  const width = 760
  const lx = 210
  const rx = width - 210
  const ly = (i: number) => PAD + (i + 0.5) * ((height - PAD * 2) / left.length)
  const ry = (i: number) => PAD + (i + 0.5) * ((height - PAD * 2) / right.length)
  const li = new Map(left.map((b, i) => [b.id, i]))
  const ri = new Map(right.map((s, i) => [s, i]))
  const active = (e: NetworkEdge) => !focus || e.beruvchi === focus || e.manba === focus
  const near = (id: string) => !focus || id === focus || net.boglanishlar.some((e) => active(e) && (e.beruvchi === id || e.manba === id))

  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <SectionTitle>Tarmoq grafi</SectionTitle>
        <div className="flex flex-wrap items-center gap-3 text-xs text-slate-500">
          {(Object.keys(EDGE_LABEL) as (keyof typeof EDGE_LABEL)[]).map((k) => (
            <span key={k} className="inline-flex items-center gap-1.5">
              <span className="inline-block h-1 w-5 rounded" style={{ background: EDGE_COLOR[k] }} />
              {EDGE_LABEL[k]}
            </span>
          ))}
          <span>· chiziq qalinligi = postlar soni</span>
          {focus && (
            <button type="button" onClick={() => setFocus(null)} className="font-medium text-brand hover:underline">
              Hammasini ko'rsatish
            </button>
          )}
        </div>
      </div>
      <div className="mt-3 overflow-x-auto">
        <svg viewBox={`0 0 ${width} ${height}`} className="h-auto w-full min-w-[640px]" role="img" aria-label="Reklama beruvchilar va manbalar grafi">
          {net.boglanishlar.map((e) => {
            const a = li.get(e.beruvchi)
            const b = ri.get(e.manba)
            if (a === undefined || b === undefined) return null
            const y1 = ly(a)
            const y2 = ry(b)
            const mid = (lx + rx) / 2
            return (
              <path
                key={`${e.beruvchi}>${e.manba}`}
                d={`M${lx + 8},${y1} C${mid},${y1} ${mid},${y2} ${rx - 8},${y2}`}
                fill="none"
                stroke={EDGE_COLOR[e.holat]}
                strokeWidth={Math.min(14, 1.5 + e.postlar * 1.5)}
                strokeLinecap="round"
                opacity={active(e) ? 0.85 : 0.08}
              >
                <title>
                  {`${left[a].nomi} → ${e.manba}: ${e.postlar} ta post, ${e.belgisiz} tasi belgisiz, ${EDGE_LABEL[e.holat]} (${e.munosabat})`}
                </title>
              </path>
            )
          })}
          {left.map((b, i) => (
            <g
              key={b.id}
              className="cursor-pointer"
              opacity={near(b.id) ? 1 : 0.3}
              onClick={() => setFocus(focus === b.id ? null : b.id)}
            >
              <circle cx={lx} cy={ly(i)} r={6} fill={focus === b.id ? 'var(--color-brand)' : 'var(--color-slate-700)'} />
              <text x={lx - 12} y={ly(i)} textAnchor="end" dominantBaseline="middle" className="fill-slate-800 text-[12px] font-medium">
                {clip(b.nomi, 26)}
              </text>
            </g>
          ))}
          {right.map((s, i) => (
            <g key={s} className="cursor-pointer" opacity={near(s) ? 1 : 0.3} onClick={() => setFocus(focus === s ? null : s)}>
              <circle cx={rx} cy={ry(i)} r={6} fill={focus === s ? 'var(--color-brand)' : 'var(--color-slate-500)'} />
              <text x={rx + 12} y={ry(i)} dominantBaseline="middle" className="fill-slate-700 text-[12px]">
                {clip(`@${s.split('/').slice(1).join('/')}`, 26)}
              </text>
            </g>
          ))}
        </svg>
      </div>
      {focus && <FocusList net={net} focus={focus} />}
    </Card>
  )
}

function FocusList({ net, focus }: { net: Network; focus: string }) {
  const names = new Map(net.beruvchilar.map((b) => [b.id, b.nomi]))
  const rows = net.boglanishlar.filter((e) => e.beruvchi === focus || e.manba === focus)
  return (
    <ul className="mt-3 divide-y divide-slate-100 rounded-xl border border-slate-200 text-sm">
      {rows.map((e) => (
        <li key={`${e.beruvchi}>${e.manba}`} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2">
          <span className="inline-block size-2.5 rounded-full" style={{ background: EDGE_COLOR[e.holat] }} />
          <Link to={`/beruvchi/${encodeURIComponent(e.beruvchi)}`} className="font-medium hover:text-brand hover:underline">
            {names.get(e.beruvchi) ?? e.beruvchi}
          </Link>
          <span className="text-slate-400">→</span>
          <Link to={`/manba/${sourcePageId(e.manba)}`} className="hover:text-brand hover:underline">
            @{e.manba.split('/').slice(1).join('/')}
          </Link>
          <span className="text-slate-500">
            {e.postlar} ta post · {e.belgisiz} tasi belgisiz · {e.munosabat}
            {e.qamrov ? ` · ${shortNumber(e.qamrov)} qamrov` : ''}
            {e.oxirgi ? ` · ${relativeTime(e.oxirgi)}` : ''}
          </span>
        </li>
      ))}
    </ul>
  )
}

function MergeForm({ net, onDone }: { net: Network; onDone: () => void }) {
  const [from, setFrom] = useState('')
  const [into, setInto] = useState('')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const opts = [...net.beruvchilar].sort((a, b) => a.nomi.localeCompare(b.nomi))

  async function submit() {
    setBusy(true)
    setError(null)
    setMsg(null)
    try {
      await mergeAdvertisers(from, into)
      setMsg('Birlashtirildi (audit logga yozildi).')
      setFrom('')
      onDone()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card>
      <SectionTitle>Qo'lda birlashtirish</SectionTitle>
      <p className="mt-1 text-sm text-slate-500">
        Tizim bir xil brendni ikki xil yozuvda tanimagan bo'lsa, ularni birlashtiring. Ajratish reklama beruvchi sahifasida.
      </p>
      <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
        <select aria-label="Birlashtiriladigan" value={from} onChange={(e) => setFrom(e.target.value)} className="rounded-lg border border-slate-300 px-2 py-1.5">
          <option value="">— qaysi biri —</option>
          {opts.map((b) => (
            <option key={b.id} value={b.id}>
              {b.nomi}
            </option>
          ))}
        </select>
        <span className="text-slate-500">ni</span>
        <select aria-label="Qaysi biriga" value={into} onChange={(e) => setInto(e.target.value)} className="rounded-lg border border-slate-300 px-2 py-1.5">
          <option value="">— qaysi biriga —</option>
          {opts
            .filter((b) => b.id !== from)
            .map((b) => (
              <option key={b.id} value={b.id}>
                {b.nomi}
              </option>
            ))}
        </select>
        <Button variant="ikkinchi" onClick={submit} loading={busy} disabled={!from || !into || from === into}>
          Birlashtirish
        </Button>
        {msg && <span className="text-yashil">{msg}</span>}
        {error && <span className="text-qizil">{error}</span>}
      </div>
    </Card>
  )
}

function avg(xs: number[]) {
  return xs.reduce((s, x) => s + x, 0) / Math.max(1, xs.length)
}

function clip(s: string, n: number) {
  return s.length > n ? `${s.slice(0, n - 1)}…` : s
}
