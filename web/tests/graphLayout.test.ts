// Graf mantig'i testlari: node --test (Node 24, TypeScript turlari olib tashlanadi; paket kerak emas).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  applyFilters,
  crossings,
  DEFAULT_FILTERS,
  edgeWidth,
  exportSvg,
  groupLarge,
  mostActive,
  nodeRadius,
  orderNodes,
  positions,
  searchNodes,
  shorten,
  showsUnmarked,
  type GEdgeIn,
  type GraphIn,
} from '../src/lib/graphLayout.ts'

const E = (a: string, b: string, o: Partial<GEdgeIn> = {}): GEdgeIn => ({
  a, b, posts: 1, unmarked: 0, q: 0, s: 0, e: 0, reach: 0, last: null, platform: 'instagram', ...o,
})
const N = (id: string, reach = 0) => ({ id, label: id, reach })

test('barycenter tartibi kesishmalarni kamaytiradi (oddiy misol)', () => {
  // chapda A B C, o'ngda x y z; A-z, B-y, C-x: berilgan tartibda 3 ta kesishma, to'g'ri tartibda 0
  const left = [N('A', 3), N('B', 2), N('C', 1)]
  const right = [N('x', 3), N('y', 2), N('z', 1)]
  const edges = [E('A', 'z'), E('B', 'y'), E('C', 'x')]
  assert.equal(crossings(['A', 'B', 'C'], ['x', 'y', 'z'], edges), 3)
  const o = orderNodes(left, right, edges)
  assert.equal(crossings(o.left, o.right, edges), 0)
})

test('kattaroq misolda ham kesishmalar kamayadi va hech qachon ko\'paymaydi', () => {
  const left = 'ABCDEFGH'.split('').map((x, i) => N(x, 10 - i))
  const right = 'pqrstuvw'.split('').map((x, i) => N(x, 10 - i))
  const pairs = ['Aw', 'Av', 'Bu', 'Ct', 'Ds', 'Er', 'Fq', 'Gp', 'Hp', 'Bw']
  const edges = pairs.map((p) => E(p[0], p[1]))
  const before = crossings(left.map((n) => n.id), right.map((n) => n.id), edges)
  const o = orderNodes(left, right, edges)
  const after = crossings(o.left, o.right, edges)
  assert.ok(after < before, `${after} < ${before}`)
})

test('xavf guruhi tepada: QIZIL -> SARIQ -> binafsha -> ochiq ishsiz', () => {
  const left = [N('kul', 100), N('bin', 50), N('sar', 10), N('qiz', 1)]
  const right = [N('r1'), N('r2'), N('r3'), N('r4')]
  const edges = [E('kul', 'r1'), E('bin', 'r2', { e: 1 }), E('sar', 'r3', { s: 1 }), E('qiz', 'r4', { q: 2 })]
  const o = orderNodes(left, right, edges)
  assert.deepEqual(o.left, ['qiz', 'sar', 'bin', 'kul'])
  assert.deepEqual(o.right, ['r4', 'r3', 'r2', 'r1'])
})

const G: GraphIn = {
  left: [N('A', 10), N('B', 5), N('C', 1)],
  right: [{ ...N('ig1'), platform: 'instagram' }, { ...N('tg1'), platform: 'telegram' }],
  edges: [
    E('A', 'ig1', { q: 1, posts: 3 }),
    E('B', 'ig1', { posts: 1 }),
    E('C', 'tg1', { platform: 'telegram', s: 1, posts: 2 }),
  ],
}

test('filtrlar: faqat ochiq ishlar (standart), platforma, minimal postlar; chizig\'isiz tugun yashiriladi', () => {
  const a = applyFilters(G, DEFAULT_FILTERS)
  assert.deepEqual(a.edges.map((e) => e.a), ['A', 'C'])
  assert.deepEqual(a.left.map((n) => n.id), ['A', 'C'])
  const b = applyFilters(G, { ...DEFAULT_FILTERS, onlyOpen: false, platform: 'telegram' })
  assert.deepEqual(b.edges.map((e) => e.b), ['tg1'])
  assert.deepEqual(b.right.map((n) => n.id), ['tg1'])
  const c = applyFilters(G, { ...DEFAULT_FILTERS, onlyOpen: false, minPosts: 2 })
  assert.deepEqual(c.edges.map((e) => e.a), ['A', 'C'])
})

test("bo'sh holat: filtr hech narsa qoldirmasa grafda tugun va chiziq yo'q", () => {
  const g = applyFilters(G, { ...DEFAULT_FILTERS, minPosts: 10 })
  assert.equal(g.edges.length, 0)
  assert.equal(g.left.length + g.right.length, 0)
  assert.equal(mostActive(g), null)
})

test("ko'p tugun: top-30 qamrov bo'yicha, qolganlari '+N boshqa' guruhida, chiziqlar birlashadi", () => {
  const left = Array.from({ length: 45 }, (_, i) => N(`L${i}`, 1000 - i))
  const edges = left.map((n, i) => E(n.id, 'R', { posts: 1, q: i === 44 ? 1 : 0 }))
  const g = groupLarge({ left, right: [N('R')], edges })
  assert.equal(g.left.length, 31)
  const other = g.left.at(-1)!
  assert.equal(other.label, '+15 boshqa')
  const merged = g.edges.find((e) => e.a === other.id)!
  assert.equal(merged.posts, 15)
  assert.equal(merged.q, 1)
})

test("joylashuv: yozuvlar orasida kamida 36 px, balandlik tugunlar soniga qarab", () => {
  const { y, height } = positions(['a', 'b', 'c', 'd'], ['x', 'y'])
  const ys = ['a', 'b', 'c', 'd'].map((id) => y.get(id)!)
  for (let i = 1; i < ys.length; i++) assert.ok(ys[i] - ys[i - 1] >= 36)
  assert.ok(positions(Array.from({ length: 20 }, (_, i) => `n${i}`), ['x']).height > height)
})

test("o'lchamlar: doira 8-28 px (log), chiziq 2-12 px, nom 24 belgigacha, belgisiz ko'rsatkichi", () => {
  assert.equal(nodeRadius(0, 1e6), 8)
  assert.equal(nodeRadius(1e6, 1e6), 28)
  const mid = nodeRadius(1000, 1e6)
  assert.ok(mid > 8 && mid < 28)
  assert.equal(edgeWidth(1, 10), 2)
  assert.equal(edgeWidth(10, 10), 12)
  assert.equal(shorten('Gabriel Law Firm (Gebril Law kompaniyasi)').length, 24)
  assert.ok(showsUnmarked({ posts: 4, unmarked: 3 }))
  assert.ok(!showsUnmarked({ posts: 4, unmarked: 1 }))
})

test('qidiruv va eng faol manba', () => {
  assert.deepEqual([...searchNodes(G, '@ig')], ['ig1'])
  assert.deepEqual(mostActive(G), { id: 'ig1', label: 'ig1', brands: 2 })
})

test("eksport: mustaqil SVG — sarlavha, sana, legend, animatsiyasiz, XML-xavfsiz", () => {
  const svg = exportSvg('<path d="M0,0"><animate attributeName="width" dur="0.4s"/></path><text>A &amp; B</text>', 800, 300, {
    title: 'Reklama beruvchi ↔ manba tarmog\'i',
    subtitle: '3 reklama beruvchi · <2> manba',
    date: '2026-12-04',
    legend: [{ label: 'ochiq QIZIL', color: '#c62828' }, { label: 'yashirin reklama ehtimoli', color: '#9333ea', dashed: true }],
  })
  assert.ok(svg.startsWith('<svg xmlns="http://www.w3.org/2000/svg"'))
  assert.ok(svg.includes("Reklama beruvchi ↔ manba tarmog'i"))
  assert.ok(svg.includes('2026-12-04'))
  assert.ok(svg.includes('ochiq QIZIL') && svg.includes('stroke-dasharray="6 4"'))
  assert.ok(!svg.includes('<animate'))
  assert.ok(svg.includes('&lt;2&gt;'))
  assert.ok(svg.includes('height="426"'))
})

test("ustunlar tugun balandligi bilan: katta doiralar ham, yozuvlar ham bir-birini bosmaydi", async () => {
  const { stackColumns } = await import('../src/lib/graphLayout.ts')
  const L = [{ id: 'a', h: 64 }, { id: 'b', h: 44 }, { id: 'c', h: 20 }]
  const { y, height } = stackColumns(L, [{ id: 'x', h: 36 }])
  assert.ok(y.get('b')! - y.get('a')! >= (64 + 44) / 2)
  assert.ok(y.get('c')! - y.get('b')! >= 36)
  assert.equal(y.get('x'), 28 + (64 + 44 + 36) / 2)
  assert.equal(height, 64 + 44 + 36 + 56)
})

test("barycenter teng bo'lsa ham (haqiqiy ma'lumotdagi holat) qo'shni almashtirish kesishmani yo'qotadi", () => {
  // SARIQ: Imkaan, Gabriel; binafsha: MODAILY. asal <- Imkaan(S), MODAILY(E); otabek <- Gabriel(S)
  const left = [N('Imkaan', 9), N('Gabriel', 3), N('MODAILY', 8)]
  const right = [N('asal', 9), N('otabek', 3)]
  const edges = [E('Imkaan', 'asal', { s: 1 }), E('MODAILY', 'asal', { e: 1 }), E('Gabriel', 'otabek', { s: 1 })]
  const o = orderNodes(left, right, edges)
  assert.equal(crossings(o.left, o.right, edges), 0)
  assert.equal(o.left.at(-1), 'MODAILY') // xavf guruhi tartibi buzilmaydi
})

test("eksport izoh qatori bilan: balandlik o'sadi, matn bor", () => {
  const svg = exportSvg('<g/>', 800, 300, { title: 'T', subtitle: 'S', date: '04.12.2026 01:02', legend: [], note: 'Chiziq qalinligi = postlar soni' })
  assert.ok(svg.includes('height="446"'))
  assert.ok(svg.includes('Chiziq qalinligi = postlar soni'))
  assert.ok(svg.includes('04.12.2026 01:02'))
})
