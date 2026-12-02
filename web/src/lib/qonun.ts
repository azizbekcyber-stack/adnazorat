// "Reklama to'g'risida"gi Qonun (O'RQ-776): data/law/*.json dan (lex.uz rasmiy matni, moddalarga ajratilgan).
// Alohida chunk bo'lib yuklanadi, boshqa sahifalarni og'irlashtirmaydi.

export type Alifbo = 'latn' | 'cyrl'

export interface Modda {
  article: number
  title: string
  chapter: { no: number; title: string } | null
  lex_id: string
  paragraphs: string[]
  changes: string[]
}

export interface Bob {
  no: number
  title: string
  moddalar: Modda[]
}

export const QONUN = {
  nomi: "«Reklama to'g'risida»gi Qonun",
  raqam: "O'RQ-776",
  sana: '07.06.2022',
  lex: 'https://lex.uz/docs/-6052631',
}

const kesh: Partial<Record<Alifbo, Promise<Modda[]>>> = {}

export function qonunYukla(a: Alifbo): Promise<Modda[]> {
  kesh[a] ??= (
    a === 'latn'
      ? import('../../../data/law/orq776_uz_latn.json')
      : import('../../../data/law/orq776_uz_cyrl.json')
  ).then((m) => (m.default as { articles: Modda[] }).articles)
  return kesh[a]
}

export function boblarga(moddalar: Modda[]): Bob[] {
  const boblar: Bob[] = []
  for (const m of moddalar) {
    const no = m.chapter?.no ?? 0
    let b = boblar.find((x) => x.no === no)
    if (!b) boblar.push((b = { no, title: m.chapter?.title ?? '', moddalar: [] }))
    b.moddalar.push(m)
  }
  return boblar
}

/** lex.uz dagi moddaning o'zi. */
export const lexHavola = (m: Modda) => `${QONUN.lex}#${m.lex_id.startsWith('-') ? m.lex_id : `-${m.lex_id}`}`

/** Qidiruv uchun: kichik harf, apostrof turlari bitta. */
export const norm = (s: string) => s.toLowerCase().replace(/[ʻʼ‘’`´']/g, "'")

/** Ro'yxat bandi (1), a), yoki ":" dan keyingi ";" bilan tugaydigan qatorlar): chekinish bilan ko'rsatiladi. */
export function bandmi(p: string[], i: number): boolean {
  if (/^(\d+|[a-zа-я])\)\s/i.test(p[i])) return true
  for (let j = i - 1; j >= 0; j--) {
    if (p[j].trimEnd().endsWith(':')) return true
    if (!p[j].trimEnd().endsWith(';')) return false
  }
  return false
}
