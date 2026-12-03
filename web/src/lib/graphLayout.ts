// Reklama beruvchi <-> manba grafining sof mantig'i (React'siz, importsiz: `node --test` bilan sinaladi).
// Filtrlar, katta grafni guruhlash (top-30 + "+N boshqa"), xavf guruhlari ichida barycenter tartiblash,
// joylashuv (minimal oraliq), kesishmalar soni, o'lchamlar va eksport uchun SVG o'rami.

export type GState = 'qizil' | 'sariq' | 'binafsha' | 'kulrang'
export type Side = 'L' | 'R'

export interface GNodeIn {
  id: string
  label: string
  reach: number
  platform?: string // manba: instagram | telegram
  followers?: number | null
  bloggers?: number // reklama beruvchi: blogerlar soni
  posts?: number
  unmarkedPct?: number | null
}

export interface GEdgeIn {
  a: string // reklama beruvchi
  b: string // manba
  posts: number
  unmarked: number
  q: number // ochiq QIZIL
  s: number // ochiq SARIQ
  e: number // yashirin reklama ehtimoli
  reach: number
  last: string | null
  platform: string
  relation?: string
}

export interface GraphIn {
  left: GNodeIn[]
  right: GNodeIn[]
  edges: GEdgeIn[]
}

export interface Filters {
  onlyOpen: boolean
  platform: 'hammasi' | 'instagram' | 'telegram'
  minPosts: number
}

export const DEFAULT_FILTERS: Filters = { onlyOpen: true, platform: 'hammasi', minPosts: 1 }

export const SEVERITY: Record<GState, number> = { qizil: 0, sariq: 1, binafsha: 2, kulrang: 3 }

export function edgeState(e: Pick<GEdgeIn, 'q' | 's' | 'e'>): GState {
  return e.q > 0 ? 'qizil' : e.s > 0 ? 'sariq' : e.e > 0 ? 'binafsha' : 'kulrang'
}

export const edgeKey = (e: Pick<GEdgeIn, 'a' | 'b'>) => `${e.a}→${e.b}`

/** Filtrlar: faqat ochiq ishlar (kulrang chiziqlar yashiriladi), platforma, minimal postlar. Chizig'i qolmagan
 *  tugunlar ham yashiriladi. */
export function applyFilters(g: GraphIn, f: Filters): GraphIn {
  const edges = g.edges.filter(
    (e) =>
      e.posts >= Math.max(1, f.minPosts) &&
      (f.platform === 'hammasi' || e.platform === f.platform) &&
      (!f.onlyOpen || edgeState(e) !== 'kulrang'),
  )
  const la = new Set(edges.map((e) => e.a))
  const rb = new Set(edges.map((e) => e.b))
  return { left: g.left.filter((n) => la.has(n.id)), right: g.right.filter((n) => rb.has(n.id)), edges }
}

export const OTHER_PREFIX = '__boshqa_'

/** Ko'p tugun (> limit, standart 40): qamrov bo'yicha top-keep (30) qoladi, qolganlari "+N boshqa" tuguniga
 *  yig'iladi (har tomonda alohida); ularning chiziqlari birlashtiriladi. */
export function groupLarge(g: GraphIn, limit = 40, keep = 30): GraphIn {
  const fold = (nodes: GNodeIn[], side: Side) => {
    if (nodes.length <= limit) return { nodes, map: new Map<string, string>() }
    const sorted = [...nodes].sort((x, y) => y.reach - x.reach || x.label.localeCompare(y.label))
    const top = sorted.slice(0, keep)
    const rest = sorted.slice(keep)
    const id = `${OTHER_PREFIX}${side}`
    const other: GNodeIn = {
      id,
      label: `+${rest.length} boshqa`,
      reach: rest.reduce((t, n) => t + n.reach, 0),
      posts: rest.reduce((t, n) => t + (n.posts ?? 0), 0),
    }
    return { nodes: [...top, other], map: new Map(rest.map((n) => [n.id, id])) }
  }
  const L = fold(g.left, 'L')
  const R = fold(g.right, 'R')
  const merged = new Map<string, GEdgeIn>()
  for (const e of g.edges) {
    const a = L.map.get(e.a) ?? e.a
    const b = R.map.get(e.b) ?? e.b
    const k = `${a}→${b}`
    const m = merged.get(k)
    if (!m) merged.set(k, { ...e, a, b })
    else
      merged.set(k, {
        ...m,
        posts: m.posts + e.posts,
        unmarked: m.unmarked + e.unmarked,
        q: m.q + e.q,
        s: m.s + e.s,
        e: m.e + e.e,
        reach: m.reach + e.reach,
        last: (m.last ?? '') > (e.last ?? '') ? m.last : e.last,
      })
  }
  return { left: L.nodes, right: R.nodes, edges: [...merged.values()] }
}

/** Tugunning holati: unga bog'langan chiziqlarning eng og'iri (ochiq ishsiz: kulrang). */
export function nodeStates(edges: GEdgeIn[]): Map<string, GState> {
  const out = new Map<string, GState>()
  for (const e of edges) {
    const st = edgeState(e)
    for (const id of [e.a, e.b]) {
      const cur = out.get(id)
      if (!cur || SEVERITY[st] < SEVERITY[cur]) out.set(id, st)
    }
  }
  return out
}

/** Ikki ustundagi tartibda chiziqlar kesishmalari soni. */
export function crossings(left: string[], right: string[], edges: Pick<GEdgeIn, 'a' | 'b'>[]): number {
  const li = new Map(left.map((id, i) => [id, i]))
  const ri = new Map(right.map((id, i) => [id, i]))
  const xs = edges
    .filter((e) => li.has(e.a) && ri.has(e.b))
    .map((e) => [li.get(e.a)!, ri.get(e.b)!] as const)
  let n = 0
  for (let i = 0; i < xs.length; i++)
    for (let j = i + 1; j < xs.length; j++) if ((xs[i][0] - xs[j][0]) * (xs[i][1] - xs[j][1]) < 0) n++
  return n
}

/** Tartib: avval xavf guruhi (QIZIL -> SARIQ -> binafsha -> ochiq ishsiz), guruh ichida barycenter (bog'langan
 *  tugunlarning o'rtacha o'rni), chap va o'ng navbatma-navbat, `iterations` marta. Eng kam kesishmali tartib
 *  qaytadi (boshlang'ich tartibdan yomon bo'lmaydi). */
export function orderNodes(
  left: GNodeIn[],
  right: GNodeIn[],
  edges: GEdgeIn[],
  iterations = 6,
): { left: string[]; right: string[] } {
  const st = nodeStates(edges)
  const group = (id: string) => SEVERITY[st.get(id) ?? 'kulrang']
  const byReach = (xs: GNodeIn[]) =>
    [...xs]
      .sort((x, y) => group(x.id) - group(y.id) || y.reach - x.reach || x.label.localeCompare(y.label))
      .map((n) => n.id)
  let L = byReach(left)
  let R = byReach(right)
  const nb = new Map<string, string[]>()
  for (const e of edges) {
    nb.set(e.a, [...(nb.get(e.a) ?? []), e.b])
    nb.set(e.b, [...(nb.get(e.b) ?? []), e.a])
  }
  const sweep = (order: string[], other: string[]) => {
    const pos = new Map(other.map((id, i) => [id, i]))
    const bc = (id: string, i: number) => {
      const ps = (nb.get(id) ?? []).map((x) => pos.get(x)).filter((x): x is number => x !== undefined)
      return ps.length ? ps.reduce((a, b) => a + b, 0) / ps.length : i
    }
    // equal barycenters: the node whose farthest neighbour is lower goes lower (it pulls its edge down)
    const far = (id: string, i: number) => Math.max(i, ...(nb.get(id) ?? []).map((x) => pos.get(x) ?? -1))
    const cur = new Map(order.map((id, i) => [id, bc(id, i)]))
    const tie = new Map(order.map((id, i) => [id, far(id, i)]))
    return [...order].sort(
      (x, y) => group(x) - group(y) || cur.get(x)! - cur.get(y)! || tie.get(x)! - tie.get(y)! || x.localeCompare(y),
    )
  }
  let best = { left: L, right: R, c: crossings(L, R, edges) }
  for (let k = 0; k < iterations; k++) {
    R = sweep(R, L)
    L = sweep(L, R)
    const c = crossings(L, R, edges)
    if (c < best.c) best = { left: L, right: R, c }
  }
  // transpose: a neighbour swap inside a severity group, kept only if it removes crossings (barycenter ties)
  let { left: bl, right: br, c: bc } = best
  for (let pass = 0; pass < 8 && bc > 0; pass++) {
    let improved = false
    for (const side of ['L', 'R'] as const) {
      const cur = side === 'L' ? bl : br
      for (let i = 0; i + 1 < cur.length; i++) {
        if (group(cur[i]) !== group(cur[i + 1])) continue
        const sw = [...cur]
        ;[sw[i], sw[i + 1]] = [sw[i + 1], sw[i]]
        const c = side === 'L' ? crossings(sw, br, edges) : crossings(bl, sw, edges)
        if (c < bc) {
          if (side === 'L') bl = sw
          else br = sw
          bc = c
          improved = true
          break
        }
      }
    }
    if (!improved) break
  }
  return { left: bl, right: br }
}

export const MIN_GAP = 36

/** Y koordinatalar: har ustun o'z tugunlari bo'yicha teng taqsimlanadi, oraliq >= gap; balandlik avtomatik. */
export function positions(
  left: string[],
  right: string[],
  gap = MIN_GAP,
  pad = 28,
  leftGap = gap,
): { y: Map<string, number>; height: number } {
  const hL = left.length * leftGap
  const hR = right.length * gap
  const inner = Math.max(hL, hR, gap)
  const y = new Map<string, number>()
  left.forEach((id, i) => y.set(id, pad + (inner / left.length) * (i + 0.5)))
  right.forEach((id, i) => y.set(id, pad + (inner / right.length) * (i + 0.5)))
  return { y, height: inner + pad * 2 }
}

/** Doira radiusi qamrovga qarab: log shkala, min..max px. */
export function nodeRadius(reach: number, maxReach: number, min = 8, max = 28): number {
  if (!reach || reach <= 0 || !maxReach) return min
  const t = Math.log10(1 + reach) / Math.log10(1 + Math.max(reach, maxReach))
  return Math.round((min + (max - min) * t) * 10) / 10
}

/** Chiziq qalinligi postlar soniga qarab: 2..12 px. */
export function edgeWidth(posts: number, maxPosts: number): number {
  if (maxPosts <= 1) return 2 + Math.min(10, Math.max(0, posts - 1) * 2)
  return Math.round((2 + (10 * (Math.max(1, posts) - 1)) / (maxPosts - 1)) * 10) / 10
}

export function shorten(s: string, n = 24): string {
  return s.length > n ? `${s.slice(0, n - 1)}…` : s
}

/** "5,6 mln", "932 ming", "640". */
export function compact(n: number | null | undefined): string {
  if (n === null || n === undefined) return ''
  const f = (x: number) => (Math.round(x * 10) / 10).toString().replace('.', ',')
  if (n >= 1e6) return `${f(n / 1e6)} mln`
  if (n >= 1e3) return `${Math.round(n / 1e3)} ming`
  return String(n)
}

export const UNMARKED_SHARE = 0.5

/** Belgisiz postlar ulushi yuqori: chiziq yonida "belgisiz" ko'rsatkichi. */
export const showsUnmarked = (e: Pick<GEdgeIn, 'posts' | 'unmarked'>) => e.unmarked > 0 && e.unmarked / e.posts >= UNMARKED_SHARE

/** Qidiruv: nom (yoki id) bo'yicha mos tugunlar. */
export function searchNodes(g: GraphIn, q: string): Set<string> {
  const t = q.trim().toLowerCase().replace(/^@/, '')
  if (!t) return new Set()
  return new Set([...g.left, ...g.right].filter((n) => n.label.toLowerCase().includes(t) || n.id.toLowerCase().includes(t)).map((n) => n.id))
}

/** Eng faol manba: eng ko'p reklama beruvchi bilan bog'langan. */
export function mostActive(g: GraphIn): { id: string; label: string; brands: number } | null {
  const cnt = new Map<string, number>()
  for (const e of g.edges) cnt.set(e.b, (cnt.get(e.b) ?? 0) + 1)
  let best: [string, number] | null = null
  for (const [id, c] of cnt) if (!best || c > best[1] || (c === best[1] && id < best[0])) best = [id, c]
  if (!best) return null
  const n = g.right.find((x) => x.id === best![0])
  return { id: best[0], label: n?.label ?? best[0], brands: best[1] }
}

export interface ExportMeta {
  title: string
  subtitle: string
  date: string
  legend: { label: string; color: string; dashed?: boolean }[]
  note?: string // legend ostidagi izoh qatori
}

const esc = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')

/** Hisobot uchun mustaqil SVG: oq fon, sarlavha, sana, graf, pastda legend. `inner`: grafning SVG mazmuni
 *  (tashqi <svg> tegisiz). Animatsiya teglari olib tashlanadi (PNG'da chiziqlar to'liq ko'rinsin). */
export function exportSvg(inner: string, width: number, height: number, m: ExportMeta): string {
  const top = 70
  const bottom = m.note ? 76 : 56
  const body = inner.replace(/<animate\b[^>]*\/>/g, '').replace(/<animate\b[^>]*>[\s\S]*?<\/animate>/g, '')
  let x = 24
  const legend = m.legend
    .map((l) => {
      const item =
        `<line x1="${x}" y1="${top + height + 28}" x2="${x + 26}" y2="${top + height + 28}" stroke="${l.color}" ` +
        `stroke-width="4" stroke-linecap="round"${l.dashed ? ' stroke-dasharray="6 4"' : ''}/>` +
        `<text x="${x + 32}" y="${top + height + 32}" font-size="12" fill="#475569">${esc(l.label)}</text>`
      x += 44 + l.label.length * 6.6
      return item
    })
    .join('')
  return (
    `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height + top + bottom}" ` +
    `viewBox="0 0 ${width} ${height + top + bottom}" font-family="Inter, system-ui, sans-serif">` +
    `<rect width="100%" height="100%" fill="#ffffff"/>` +
    `<text x="24" y="32" font-size="18" font-weight="700" fill="#0f172a">${esc(m.title)}</text>` +
    `<text x="24" y="54" font-size="12" fill="#475569">${esc(m.subtitle)}</text>` +
    `<text x="${width - 24}" y="32" font-size="12" fill="#64748b" text-anchor="end">${esc(m.date)}</text>` +
    `<g transform="translate(0 ${top})">${body}</g>${legend}` +
    (m.note ? `<text x="24" y="${top + height + 56}" font-size="11" fill="#64748b">${esc(m.note)}</text>` : '') +
    `</svg>`
  )
}

/** Har tugunning o'z balandligi (yozuv qatorlari, doira diametri) bilan ustunlarni yig'ish: qo'shni tugunlar
 *  markazlari orasidagi masofa >= ikkalasining yarim balandliklari yig'indisi (va >= MIN_GAP). Qisqa ustun
 *  bo'shliqni teng taqsimlaydi; balandlik avtomatik. */
export function stackColumns(
  left: { id: string; h: number }[],
  right: { id: string; h: number }[],
  pad = 28,
): { y: Map<string, number>; height: number } {
  const need = (xs: { h: number }[]) => xs.reduce((t, x) => t + Math.max(MIN_GAP, x.h), 0)
  const inner = Math.max(need(left), need(right), MIN_GAP)
  const y = new Map<string, number>()
  for (const col of [left, right]) {
    if (!col.length) continue
    const extra = (inner - need(col)) / col.length
    let cur = pad
    for (const n of col) {
      const h = Math.max(MIN_GAP, n.h) + extra
      y.set(n.id, cur + h / 2)
      cur += h
    }
  }
  return { y, height: inner + pad * 2 }
}
