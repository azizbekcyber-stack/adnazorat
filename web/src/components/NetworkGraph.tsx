// Reklama beruvchi <-> manba tarmog'i (TARMOQ=1): o'z SVG va React kodimiz, kutubxonasiz.
// Tartib, filtrlar va o'lchamlar: lib/graphLayout.ts (sof, testlangan). Ranglar va shriftlar SVG atributlarida
// (CSS klasslarisiz): eksport qilingan SVG/PNG ilovadan tashqarida ham xuddi shunday ko'rinadi.
import { useEffect, useMemo, useRef, useState, type MouseEvent as ReactMouseEvent } from 'react'
import { Link } from 'react-router'
import {
  applyFilters,
  compact,
  DEFAULT_FILTERS,
  edgeKey,
  edgeState,
  edgeWidth,
  exportSvg,
  groupLarge,
  mostActive,
  nodeRadius,
  nodeStates,
  OTHER_PREFIX,
  orderNodes,
  searchNodes,
  shorten,
  showsUnmarked,
  stackColumns,
  type Filters,
  type GEdgeIn,
  type GNodeIn,
  type GraphIn,
  type GState,
} from '../lib/graphLayout'
import { sourcePageId, type Network } from '../lib/network'
import { Card } from './ui'

const COLOR: Record<GState, string> = { qizil: '#c62828', sariq: '#d99a00', binafsha: '#9333ea', kulrang: '#94a3b8' }
const LABEL: Record<GState, string> = {
  qizil: 'ochiq QIZIL',
  sariq: 'ochiq SARIQ',
  binafsha: 'yashirin reklama ehtimoli',
  kulrang: "ochiq ish yo'q",
}
const DASH: Partial<Record<GState, string>> = { binafsha: '7 5' } // faqat rangga tayanmaslik uchun
const SEV: Record<GState, number> = { qizil: 0, sariq: 1, binafsha: 2, kulrang: 3 }
const TEXT = '#0f172a'
const MUTED = '#64748b'
const W = 980
const LX = 330 // reklama beruvchilar ustuni
const RX = 640 // manbalar ustuni
const DIM = 0.15
const EDGE_OPACITY = 0.6
const FONT = 'Inter Variable, Inter, system-ui, sans-serif'
const RING = '#1d4ed8'

type Target = { kind: 'node'; id: string } | { kind: 'edge'; key: string } | null

/** Server ma'lumoti -> graf kirishi. */
function toGraph(net: Network): GraphIn {
  return {
    left: net.beruvchilar.map((b) => ({
      id: b.id,
      label: b.nomi,
      reach: b.qamrov,
      bloggers: b.blogerlar,
      posts: b.postlar,
      unmarkedPct: b.belgisiz_foiz,
    })),
    right: net.manbalar.map((m) => ({
      id: m.id,
      label: `@${m.kanal}`,
      reach: m.qamrov ?? 0,
      platform: m.platforma,
      followers: m.obunachilar ?? null,
      posts: m.postlar ?? 0,
    })),
    edges: net.boglanishlar.map((e) => ({
      a: e.beruvchi,
      b: e.manba,
      posts: e.postlar,
      unmarked: e.belgisiz,
      q: e.ochiq_qizil,
      s: e.ochiq_sariq,
      e: e.binafsha,
      reach: e.qamrov,
      last: e.oxirgi,
      platform: e.manba.split('/')[0],
      relation: e.munosabat,
    })),
  }
}

/** focus: shu tugun tanlangan holda ochiladi (reklama beruvchi sahifasidagi kichik tarmoqdan); uning ochiq ishi
 *  bo'lmasa "Faqat ochiq ishlar" o'chiq holda boshlanadi (aks holda tugun ko'rinmasdi). */
export function NetworkGraph({ net, focus: initial = null }: { net: Network; focus?: string | null }) {
  const base = useMemo(() => toGraph(net), [net])
  const [filters, setFilters] = useState<Filters>(() => {
    const open = base.edges.some((e) => (e.a === initial || e.b === initial) && edgeState(e) !== 'kulrang')
    return initial && !open ? { ...DEFAULT_FILTERS, onlyOpen: false } : DEFAULT_FILTERS
  })
  const [query, setQuery] = useState('')
  const [hover, setHover] = useState<Target>(null)
  const [selected, setSelected] = useState<Target>(() =>
    initial && [...base.left, ...base.right].some((n) => n.id === initial) ? { kind: 'node', id: initial } : null,
  )
  const card = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (initial) card.current?.scrollIntoView({ block: 'start' })
  }, [initial])
  const [tip, setTip] = useState<{ x: number; y: number } | null>(null)
  const box = useRef<HTMLDivElement>(null)
  const svgRef = useRef<SVGSVGElement>(null)
  const reduced = typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches

  const g = useMemo(() => groupLarge(applyFilters(base, filters)), [base, filters])
  const layout = useMemo(() => {
    const order = orderNodes(g.left, g.right, g.edges)
    const byId = new Map([...g.left, ...g.right].map((n) => [n.id, n]))
    const maxReach = Math.max(1, ...[...g.left, ...g.right].map((n) => n.reach))
    const r = new Map([...byId.values()].map((n) => [n.id, nodeRadius(n.reach, maxReach)]))
    const { y, height } = stackColumns(
      order.left.map((id) => ({ id, h: Math.max(46, 2 * r.get(id)! + 10) })), // nom + kichik qator
      order.right.map((id) => ({ id, h: Math.max(40, 2 * r.get(id)! + 10) })),
    )
    const base = { y, r, maxPosts: Math.max(1, ...g.edges.map((e) => e.posts)) }
    // "belgisiz" labels: the most severe edges first; a label that would overlap a placed one tries another point
    // along its curve, else it is left out (the tooltip still has the count)
    const marks = new Map<string, { x: number; y: number }>()
    const placed: { x: number; y: number }[] = []
    for (const e of [...g.edges].filter(showsUnmarked).sort((p, q) => SEV[edgeState(p)] - SEV[edgeState(q)] || q.posts - p.posts)) {
      const c = curve(e, base)
      for (const t of [0.28, 0.42, 0.16, 0.56]) {
        const p = at(t, c)
        if (placed.every((o) => Math.abs(o.x - p.x) > 58 || Math.abs(o.y - p.y) > 18)) {
          placed.push(p)
          marks.set(edgeKey(e), p)
          break
        }
      }
    }
    return { order, byId, r, y, height, states: nodeStates(g.edges), maxPosts: base.maxPosts, marks }
  }, [g])
  const found = useMemo(() => searchNodes(g, query), [g, query])
  const active = mostActive(base)

  const focus: Target = hover ?? selected
  const related = useMemo(() => {
    const nodes = new Set<string>()
    const edges = new Set<string>()
    if (focus?.kind === 'node') {
      nodes.add(focus.id)
      for (const e of g.edges)
        if (e.a === focus.id || e.b === focus.id) {
          edges.add(edgeKey(e))
          nodes.add(e.a)
          nodes.add(e.b)
        }
    } else if (focus?.kind === 'edge') {
      const e = g.edges.find((x) => edgeKey(x) === focus.key)
      if (e) {
        edges.add(focus.key)
        nodes.add(e.a)
        nodes.add(e.b)
      }
    } else if (found.size) {
      for (const id of found) nodes.add(id)
      for (const e of g.edges)
        if (found.has(e.a) || found.has(e.b)) {
          edges.add(edgeKey(e))
          nodes.add(e.a)
          nodes.add(e.b)
        }
    }
    return { nodes, edges, any: !!focus || found.size > 0 }
  }, [focus, g, found])

  const move = (ev: ReactMouseEvent) => {
    const r = box.current?.getBoundingClientRect()
    if (r) setTip({ x: ev.clientX - r.left, y: ev.clientY - r.top })
  }
  const enter = (t: Target) => (ev: ReactMouseEvent) => {
    setHover(t)
    move(ev)
  }
  const leave = () => {
    setHover(null)
    setTip(null)
  }
  const pick = (t: Target) => (ev: ReactMouseEvent) => {
    ev.stopPropagation()
    setSelected((cur) => (cur && t && JSON.stringify(cur) === JSON.stringify(t) ? null : t))
  }

  const summary =
    `${net.jami.beruvchilar} reklama beruvchi · ${net.jami.manbalar} manba · ` +
    `${net.jami.ochiq_qizil + net.jami.ochiq_sariq + net.jami.binafsha} ta ochiq ish` +
    (active ? ` · eng faol: ${active.label} (${active.brands} brend)` : '')

  async function download(kind: 'svg' | 'png') {
    const svg = svgRef.current
    if (!svg) return
    // the report shows the whole graph: no hover / selection dimming, no selection ring
    const clone = svg.cloneNode(true) as SVGSVGElement
    clone.querySelectorAll(`[opacity="${DIM}"]`).forEach((el) => el.setAttribute('opacity', '1'))
    clone.querySelectorAll(`circle[stroke="${RING}"]`).forEach((el) => el.remove())
    const d = new Date()
    const two = (n: number) => String(n).padStart(2, '0')
    const stamp = `${two(d.getDate())}.${two(d.getMonth() + 1)}.${d.getFullYear()} ${two(d.getHours())}:${two(d.getMinutes())}`
    const text = exportSvg(clone.innerHTML, W, layout.height, {
      title: "Reklama beruvchi ↔ manba tarmog'i",
      subtitle: summary + filterNote(filters, query),
      date: stamp,
      note: "Chiziq qalinligi = postlar soni · doira = qamrov (log shkala) · «belgisiz» = postlarning yarmi va undan ko'pi belgisiz",
      legend: [
        ...(['qizil', 'sariq', 'binafsha', 'kulrang'] as GState[]).map((s) => ({ label: LABEL[s], color: COLOR[s], dashed: !!DASH[s] })),
      ],
    })
    const name = `tarmoq-${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`
    const blob = new Blob([text], { type: 'image/svg+xml;charset=utf-8' })
    if (kind === 'svg') return save(blob, `${name}.svg`)
    const url = URL.createObjectURL(blob)
    try {
      const img = new Image()
      await new Promise<void>((ok, bad) => {
        img.onload = () => ok()
        img.onerror = () => bad(new Error('SVG rasmga aylanmadi'))
        img.src = url
      })
      const canvas = document.createElement('canvas')
      canvas.width = img.width * 2
      canvas.height = img.height * 2
      const ctx = canvas.getContext('2d')!
      ctx.scale(2, 2)
      ctx.drawImage(img, 0, 0)
      const png = await new Promise<Blob | null>((ok) => canvas.toBlob(ok, 'image/png'))
      if (png) save(png, `${name}.png`)
    } finally {
      URL.revokeObjectURL(url)
    }
  }

  const sel = selected
  return (
    <div ref={card} className="scroll-mt-20">
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold tracking-tight text-slate-900">Reklama beruvchi ↔ manba tarmog'i</h2>
          <p className="mt-0.5 text-sm text-slate-600">{summary}</p>
        </div>
        <div className="flex items-center gap-2 text-sm">
          <span className="text-xs text-slate-500">Grafni yuklab olish:</span>
          <button type="button" onClick={() => download('svg')} className="rounded-md border border-slate-300 px-2 py-1 text-xs font-medium hover:bg-slate-50">
            SVG
          </button>
          <button type="button" onClick={() => download('png')} className="rounded-md border border-slate-300 px-2 py-1 text-xs font-medium hover:bg-slate-50">
            PNG
          </button>
        </div>
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-2 rounded-xl bg-slate-50 px-3 py-2 text-sm">
        <label className="inline-flex items-center gap-1.5">
          <input type="checkbox" checked={filters.onlyOpen} onChange={(e) => setFilters({ ...filters, onlyOpen: e.target.checked })} />
          Faqat ochiq ishlar
        </label>
        <label className="inline-flex items-center gap-1.5">
          Platforma
          <select
            value={filters.platform}
            onChange={(e) => setFilters({ ...filters, platform: e.target.value as Filters['platform'] })}
            className="rounded-md border border-slate-300 bg-white px-1.5 py-0.5"
          >
            <option value="hammasi">hammasi</option>
            <option value="instagram">Instagram</option>
            <option value="telegram">Telegram</option>
          </select>
        </label>
        <label className="inline-flex items-center gap-1.5">
          Kamida
          <input
            type="number"
            min={1}
            value={filters.minPosts}
            onChange={(e) => setFilters({ ...filters, minPosts: Math.max(1, Number(e.target.value) || 1) })}
            className="w-14 rounded-md border border-slate-300 bg-white px-1.5 py-0.5"
          />
          post
        </label>
        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Qidirish: brend yoki @manba"
          aria-label="Graf bo'yicha qidirish"
          className="min-w-48 flex-1 rounded-md border border-slate-300 bg-white px-2 py-0.5"
        />
        {query && <span className="text-xs text-slate-500">{found.size ? `${found.size} ta topildi` : 'topilmadi'}</span>}
      </div>

      {g.edges.length === 0 ? (
        <div className="mt-4 rounded-xl border border-dashed border-slate-300 px-4 py-12 text-center text-sm text-slate-500">
          Tanlangan filtr bo'yicha bog'lanish yo'q
          {filters.onlyOpen && <div className="mt-1 text-xs">«Faqat ochiq ishlar» ni o'chirsangiz, ochiq ishsiz bog'lanishlar ham ko'rinadi.</div>}
        </div>
      ) : (
        <div className={`mt-4 grid gap-4 ${sel ? 'lg:grid-cols-[minmax(0,1fr)_300px]' : ''}`}>
          <div ref={box} className="relative min-w-0 overflow-x-auto" onMouseMove={hover ? move : undefined}>
            <svg
              ref={svgRef}
              viewBox={`0 0 ${W} ${layout.height}`}
              className="h-auto w-full min-w-[720px]"
              role="img"
              aria-label="Reklama beruvchilar va manbalar grafi"
              fontFamily={FONT}
            >
              <rect x={0} y={0} width={W} height={layout.height} fill="#ffffff" onClick={() => setSelected(null)} />
              <defs>
                <clipPath id="tarmoq-chizish">
                  <rect x={0} y={0} width={W} height={layout.height}>
                    {!reduced && <animate attributeName="width" from="0" to={W} dur="0.4s" fill="freeze" />}
                  </rect>
                </clipPath>
              </defs>
              <g clipPath="url(#tarmoq-chizish)">
                {g.edges.map((e) => (
                  <Edge
                    key={edgeKey(e)}
                    e={e}
                    layout={layout}
                    mark={layout.marks.get(edgeKey(e)) ?? null}
                    dim={related.any && !related.edges.has(edgeKey(e))}
                    onEnter={enter({ kind: 'edge', key: edgeKey(e) })}
                    onLeave={leave}
                    onClick={pick({ kind: 'edge', key: edgeKey(e) })}
                  />
                ))}
              </g>
              {layout.order.left.map((id) => (
                <AdvertiserNode
                  key={id}
                  n={layout.byId.get(id)!}
                  y={layout.y.get(id)!}
                  r={layout.r.get(id)!}
                  state={layout.states.get(id) ?? 'kulrang'}
                  dim={related.any && !related.nodes.has(id)}
                  ring={found.has(id) || (sel?.kind === 'node' && sel.id === id)}
                  onEnter={enter({ kind: 'node', id })}
                  onLeave={leave}
                  onClick={pick({ kind: 'node', id })}
                />
              ))}
              {layout.order.right.map((id) => (
                <SourceNode
                  key={id}
                  n={layout.byId.get(id)!}
                  y={layout.y.get(id)!}
                  r={layout.r.get(id)!}
                  state={layout.states.get(id) ?? 'kulrang'}
                  dim={related.any && !related.nodes.has(id)}
                  ring={found.has(id) || (sel?.kind === 'node' && sel.id === id)}
                  onEnter={enter({ kind: 'node', id })}
                  onLeave={leave}
                  onClick={pick({ kind: 'node', id })}
                />
              ))}
            </svg>
            {hover && tip && <Tooltip target={hover} g={g} byId={layout.byId} x={tip.x} y={tip.y} />}
          </div>
          {sel && <DetailPanel target={sel} g={g} byId={layout.byId} onClose={() => setSelected(null)} />}
        </div>
      )}

      <Legend />
    </Card>
    </div>
  )
}

function filterNote(f: Filters, q: string) {
  const parts = [f.onlyOpen ? 'faqat ochiq ishlar' : 'barcha bog‘lanishlar']
  if (f.platform !== 'hammasi') parts.push(f.platform)
  if (f.minPosts > 1) parts.push(`kamida ${f.minPosts} post`)
  if (q) parts.push(`qidiruv: ${q}`)
  return ` · filtr: ${parts.join(', ')}`
}

function save(blob: Blob, name: string) {
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = name
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 1000)
}

type Layout = {
  y: Map<string, number>
  r: Map<string, number>
  maxPosts: number
}

function curve(e: GEdgeIn, l: Layout) {
  const x1 = LX + l.r.get(e.a)! + 2
  const x2 = RX - l.r.get(e.b)! - 2
  const y1 = l.y.get(e.a)!
  const y2 = l.y.get(e.b)!
  const mx = (x1 + x2) / 2
  return { d: `M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}`, x1, x2, y1, y2 }
}

/** Bezier nuqtasi t (0..1) da. */
function at(t: number, c: ReturnType<typeof curve>) {
  const mx = (c.x1 + c.x2) / 2
  const u = 1 - t
  const x = u ** 3 * c.x1 + 3 * u * u * t * mx + 3 * u * t * t * mx + t ** 3 * c.x2
  const y = u ** 3 * c.y1 + 3 * u * u * t * c.y1 + 3 * u * t * t * c.y2 + t ** 3 * c.y2
  return { x, y }
}

function Edge({
  e,
  layout,
  mark,
  dim,
  onEnter,
  onLeave,
  onClick,
}: {
  e: GEdgeIn
  layout: Layout
  mark: { x: number; y: number } | null
  dim: boolean
  onEnter: (ev: ReactMouseEvent) => void
  onLeave: () => void
  onClick: (ev: ReactMouseEvent) => void
}) {
  const st = edgeState(e)
  const c = curve(e, layout)
  const w = edgeWidth(e.posts, layout.maxPosts)
  return (
    <g opacity={dim ? DIM : 1} style={{ cursor: 'pointer' }} onMouseEnter={onEnter} onMouseLeave={onLeave} onClick={onClick}>
      <path d={c.d} fill="none" stroke={COLOR[st]} strokeOpacity={EDGE_OPACITY} strokeWidth={w} strokeLinecap="round" strokeDasharray={DASH[st]} />
      <path d={c.d} fill="none" stroke="transparent" strokeWidth={Math.max(w, 12)} />
      {mark && (
        <g transform={`translate(${mark.x} ${mark.y - w / 2 - 9})`}>
          <rect x={-25} y={-8} width={50} height={15} rx={7.5} fill="#ffffff" stroke={COLOR[st]} strokeOpacity={0.5} />
          <text x={0} y={3} textAnchor="middle" fontSize={9.5} fontWeight={600} fill={COLOR[st] === COLOR.kulrang ? MUTED : COLOR[st]}>
            belgisiz
          </text>
        </g>
      )}
    </g>
  )
}

type NodeProps = {
  n: GNodeIn
  y: number
  r: number
  state: GState
  dim: boolean
  ring: boolean
  onEnter: (ev: ReactMouseEvent) => void
  onLeave: () => void
  onClick: (ev: ReactMouseEvent) => void
}

function Circle({ cx, y, r, state, ring }: { cx: number; y: number; r: number; state: GState; ring: boolean }) {
  return (
    <>
      {ring && <circle cx={cx} cy={y} r={r + 5} fill="none" stroke={RING} strokeWidth={2.5} />}
      <circle cx={cx} cy={y} r={r} fill={COLOR[state]} fillOpacity={state === 'kulrang' ? 0.55 : 0.9} stroke="#ffffff" strokeWidth={2} />
    </>
  )
}

function AdvertiserNode({ n, y, r, state, dim, ring, onEnter, onLeave, onClick }: NodeProps) {
  const other = n.id.startsWith(OTHER_PREFIX)
  const sub = other
    ? `${n.posts ?? 0} post`
    : [`${n.bloggers ?? 0} bloger`, `${n.posts ?? 0} post`, n.unmarkedPct !== null && n.unmarkedPct !== undefined ? `${n.unmarkedPct}% belgisiz` : null]
        .filter(Boolean)
        .join(' · ')
  return (
    <g opacity={dim ? DIM : 1} style={{ cursor: 'pointer' }} onMouseEnter={onEnter} onMouseLeave={onLeave} onClick={onClick}>
      <title>{n.label}</title>
      <Circle cx={LX} y={y} r={r} state={state} ring={ring} />
      <text x={LX - r - 10} y={y - 3} textAnchor="end" fontSize={13.5} fontWeight={ring ? 700 : 600} fill={TEXT}>
        {shorten(n.label)}
      </text>
      <text x={LX - r - 10} y={y + 13} textAnchor="end" fontSize={11} fill={MUTED}>
        {sub}
      </text>
    </g>
  )
}

const IG = (
  <>
    <rect x="3.5" y="3.5" width="17" height="17" rx="5" />
    <circle cx="12" cy="12" r="4" />
  </>
)
const TG = <path d="M21 4L3 11.5l6 2.2M21 4l-3 16-6.5-5.3M21 4L9 13.7m0 0V19l2.5-3.3" />

function SourceNode({ n, y, r, state, dim, ring, onEnter, onLeave, onClick }: NodeProps) {
  const x = RX + r + 10
  return (
    <g opacity={dim ? DIM : 1} style={{ cursor: 'pointer' }} onMouseEnter={onEnter} onMouseLeave={onLeave} onClick={onClick}>
      <title>{n.label}</title>
      <Circle cx={RX} y={y} r={r} state={state} ring={ring} />
      {n.platform && (
        <g transform={`translate(${x} ${y - 15}) scale(0.58)`} fill="none" stroke={MUTED} strokeWidth={2} strokeLinecap="round" strokeLinejoin="round">
          {n.platform === 'telegram' ? TG : IG}
        </g>
      )}
      <text x={x + (n.platform ? 18 : 0)} y={y - 3} fontSize={13.5} fontWeight={ring ? 700 : 600} fill={TEXT}>
        {shorten(n.label)}
      </text>
      <text x={x + (n.platform ? 18 : 0)} y={y + 13} fontSize={11} fill={MUTED}>
        {[n.followers ? `${compact(n.followers)} obunachi` : null, n.reach ? `${compact(n.reach)} qamrov` : null].filter(Boolean).join(' · ') ||
          `${n.posts ?? 0} post`}
      </text>
    </g>
  )
}

function edgeRows(t: Target, g: GraphIn) {
  if (!t) return []
  if (t.kind === 'edge') return g.edges.filter((e) => edgeKey(e) === t.key)
  return g.edges.filter((e) => e.a === t.id || e.b === t.id).sort((x, y) => edgeState(x).localeCompare(edgeState(y)) || y.posts - x.posts)
}

function Tooltip({ target, g, byId, x, y }: { target: Target; g: GraphIn; byId: Map<string, GNodeIn>; x: number; y: number }) {
  const rows = edgeRows(target, g)
  const sum = rows.reduce(
    (t, e) => ({ posts: t.posts + e.posts, unmarked: t.unmarked + e.unmarked, q: t.q + e.q, s: t.s + e.s, e: t.e + e.e, reach: t.reach + e.reach, last: (t.last ?? '') > (e.last ?? '') ? t.last : e.last }),
    { posts: 0, unmarked: 0, q: 0, s: 0, e: 0, reach: 0, last: null as string | null },
  )
  const one = target?.kind === 'edge' ? rows[0] : null
  const node = target?.kind === 'node' ? byId.get(target.id) : null
  return (
    <div
      role="tooltip"
      className="pointer-events-none absolute z-10 w-64 rounded-lg border border-slate-200 bg-white/95 px-3 py-2 text-xs shadow-lg"
      style={{ left: Math.min(x + 14, (typeof window !== 'undefined' ? window.innerWidth : 1200) - 300), top: y + 14 }}
    >
      {one ? (
        <div className="font-semibold text-slate-900">
          {byId.get(one.a)?.label} → {byId.get(one.b)?.label}
        </div>
      ) : (
        <div className="font-semibold text-slate-900">{node?.label}</div>
      )}
      <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-slate-600">
        {node && (
          <>
            <dt>{node.id.includes('/') ? 'Reklama beruvchilar' : 'Manbalar'}</dt>
            <dd className="text-right tabular-nums">{rows.length}</dd>
          </>
        )}
        <dt>Postlar</dt>
        <dd className="text-right tabular-nums">{sum.posts}</dd>
        <dt>Belgisiz</dt>
        <dd className="text-right tabular-nums">{sum.unmarked}</dd>
        <dt>Ochiq ishlar (Q/S/E)</dt>
        <dd className="text-right tabular-nums">
          {sum.q} / {sum.s} / {sum.e}
        </dd>
        <dt>Qamrov</dt>
        <dd className="text-right tabular-nums">{sum.reach ? compact(sum.reach) : '—'}</dd>
        <dt>Oxirgi</dt>
        <dd className="text-right">{sum.last ? sum.last.slice(0, 10) : '—'}</dd>
        {one?.relation && (
          <>
            <dt>Munosabat</dt>
            <dd className="text-right">{one.relation}</dd>
          </>
        )}
      </dl>
    </div>
  )
}

function DetailPanel({ target, g, byId, onClose }: { target: Target; g: GraphIn; byId: Map<string, GNodeIn>; onClose: () => void }) {
  const rows = edgeRows(target, g)
  const isSource = (id: string) => id.includes('/')
  const node = target?.kind === 'node' ? byId.get(target.id) : null
  const edge = target?.kind === 'edge' ? rows[0] : null
  const other = !!node?.id.startsWith(OTHER_PREFIX)
  const profile = (id: string) => (isSource(id) ? `/manba/${sourcePageId(id)}` : `/beruvchi/${encodeURIComponent(id)}`)
  const posts = (id: string) =>
    isSource(id) ? `/kuzatuv?manba=${encodeURIComponent(sourcePageId(id))}&holat=hammasi` : `/beruvchi/${encodeURIComponent(id)}?bolim=postlar`
  return (
    <aside className="rounded-xl border border-slate-200 bg-slate-50 p-4 text-sm">
      <div className="flex items-start justify-between gap-2">
        <div className="font-semibold break-words text-slate-900">
          {node ? node.label : edge ? `${byId.get(edge.a)?.label} → ${byId.get(edge.b)?.label}` : ''}
        </div>
        <button type="button" onClick={onClose} aria-label="Yopish" className="text-slate-400 hover:text-slate-700">
          ✕
        </button>
      </div>
      <div className="mt-0.5 text-xs text-slate-500">{rows.length} ta bog'lanish</div>
      <ul className="mt-3 max-h-80 space-y-2 overflow-y-auto">
        {rows.map((e) => {
          const st = edgeState(e)
          const otherEnd = node ? (e.a === node.id ? e.b : e.a) : null
          return (
            <li key={edgeKey(e)} className="rounded-lg bg-white px-2.5 py-2 ring-1 ring-slate-200">
              <div className="flex items-center gap-2">
                <span className="inline-block h-1 w-4 rounded" style={{ background: COLOR[st] }} />
                <span className="font-medium text-slate-800">{otherEnd ? byId.get(otherEnd)?.label : LABEL[st]}</span>
              </div>
              <div className="mt-0.5 text-xs text-slate-500">
                {e.posts} post · {e.unmarked} belgisiz · Q/S/E {e.q}/{e.s}/{e.e}
                {e.reach ? ` · ${compact(e.reach)} qamrov` : ''}
                {e.relation ? ` · ${e.relation}` : ''}
              </div>
            </li>
          )
        })}
      </ul>
      {!other && (
        <div className="mt-3 flex flex-wrap gap-2">
          {(node ? [node.id] : edge ? [edge.a, edge.b] : []).map((id) => (
            <span key={id} className="flex flex-wrap gap-2">
              <Link to={profile(id)} className="rounded-md bg-brand px-2.5 py-1 text-xs font-medium text-white hover:bg-brand-hover">
                Profilni ochish{edge ? `: ${shorten(byId.get(id)?.label ?? id, 14)}` : ''}
              </Link>
              <Link to={posts(id)} className="rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium hover:bg-slate-50">
                Postlarni ko'rish
              </Link>
            </span>
          ))}
        </div>
      )}
    </aside>
  )
}

function Legend() {
  return (
    <div className="mt-4 flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-slate-100 pt-3 text-xs text-slate-600">
      {(['qizil', 'sariq', 'binafsha', 'kulrang'] as GState[]).map((s) => (
        <span key={s} className="inline-flex items-center gap-1.5">
          <svg width="28" height="8" aria-hidden>
            <line x1="2" y1="4" x2="26" y2="4" stroke={COLOR[s]} strokeWidth="4" strokeLinecap="round" strokeDasharray={DASH[s]} />
          </svg>
          {LABEL[s]}
        </span>
      ))}
      <span>· chiziq qalinligi = postlar soni</span>
      <span>· doira = qamrov (log shkala)</span>
      <span>· «belgisiz» = postlarning yarmi va undan ko'pi belgisiz</span>
    </div>
  )
}
