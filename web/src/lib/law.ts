// "Reklama to'g'risida"gi Qonun (O'RQ-776): data/law/*.json dan (lex.uz rasmiy matni, moddalarga ajratilgan).
// Alohida chunk bo'lib yuklanadi, boshqa sahifalarni og'irlashtirmaydi.

export type Alphabet = 'latn' | 'cyrl'

export interface Article {
  article: number
  title: string
  chapter: { no: number; title: string } | null
  lex_id: string
  paragraphs: string[]
  changes: string[]
}

export interface Chapter {
  no: number
  title: string
  moddalar: Article[]
}

export const LAW = {
  title: "«Reklama to'g'risida»gi Qonun",
  number: "O'RQ-776",
  date: '07.06.2022',
  lex: 'https://lex.uz/docs/-6052631',
}

const cache: Partial<Record<Alphabet, Promise<Article[]>>> = {}

export function loadLaw(a: Alphabet): Promise<Article[]> {
  cache[a] ??= (
    a === 'latn'
      ? import('../../../data/law/orq776_uz_latn.json')
      : import('../../../data/law/orq776_uz_cyrl.json')
  ).then((m) => (m.default as { articles: Article[] }).articles)
  return cache[a]
}

export function toChapters(articles: Article[]): Chapter[] {
  const chapters: Chapter[] = []
  for (const m of articles) {
    const no = m.chapter?.no ?? 0
    let b = chapters.find((x) => x.no === no)
    if (!b) chapters.push((b = { no, title: m.chapter?.title ?? '', moddalar: [] }))
    b.moddalar.push(m)
  }
  return chapters
}

/** lex.uz dagi moddaning o'zi. */
export const lexLink = (m: Article) => `${LAW.lex}#${m.lex_id.startsWith('-') ? m.lex_id : `-${m.lex_id}`}`

/** Qidiruv uchun: kichik harf, apostrof turlari bitta. */
export const norm = (s: string) => s.toLowerCase().replace(/[ʻʼ‘’`´']/g, "'")

/** Ro'yxat bandi (1), a), yoki ":" dan keyingi ";" bilan tugaydigan qatorlar): chekinish bilan ko'rsatiladi. */
export function isItem(p: string[], i: number): boolean {
  if (/^(\d+|[a-zа-я])\)\s/i.test(p[i])) return true
  for (let j = i - 1; j >= 0; j--) {
    if (p[j].trimEnd().endsWith(':')) return true
    if (!p[j].trimEnd().endsWith(';')) return false
  }
  return false
}
