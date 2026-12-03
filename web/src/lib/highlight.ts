// Matnni topilma parchalari bo'yicha bo'laklarga ajratish.
// start/end Python belgi tartibi: JS'da emoji 2 ta UTF-16 birlik, shuning uchun Array.from (docs/14, 6-bo'lim).
import { SEVERITY_ORDER } from './format'
import type { Severity, Report } from './types'

export interface Mark {
  /** Topilma (T1) yoki eslatma id si */
  id: string
  /** null: eslatma (kulrang) */
  severity: Severity | null
  /** true: "missing" topilmaning dalili (qoida nega qo'llandi), parchaning o'zi emas */
  evidence: boolean
}

export interface Chunk {
  text: string
  marks: Mark[]
}

function weight(b: Mark): number {
  return (b.severity ? SEVERITY_ORDER[b.severity] * 2 : 0) + (b.evidence ? 0 : 1)
}

/** Bo'lakning asosiy belgisi: eng og'ir daraja, keyin to'g'ridan-to'g'ri parcha. */
export function primary(marks: Mark[]): Mark | null {
  return marks.reduce<Mark | null>((a, b) => (a === null || weight(b) > weight(a) ? b : a), null)
}

export function toChunks(h: Report): Chunk[] {
  const marks = Array.from(h.matn)
  const n = marks.length
  const ranges: { start: number; end: number; mark: Mark }[] = []

  for (const t of h.topilmalar) {
    for (const p of t.parchalar) ranges.push({ ...p, mark: { id: t.id, severity: t.daraja, evidence: false } })
    for (const p of t.dalil) ranges.push({ ...p, mark: { id: t.id, severity: t.daraja, evidence: true } })
  }
  for (const e of h.eslatmalar) {
    for (const p of e.parchalar) ranges.push({ ...p, mark: { id: e.id, severity: null, evidence: false } })
  }

  const borders = new Set([0, n])
  for (const o of ranges) {
    borders.add(Math.max(0, Math.min(n, o.start)))
    borders.add(Math.max(0, Math.min(n, o.end)))
  }
  const points = [...borders].sort((a, b) => a - b)

  const result: Chunk[] = []
  for (let i = 0; i < points.length - 1; i++) {
    const [a, b] = [points[i], points[i + 1]]
    if (a === b) continue
    const over = ranges.filter((o) => o.start <= a && o.end >= b).map((o) => o.mark)
    // Bir topilma bir bo'lakda bir marta.
    const single = over.filter((x, j) => over.findIndex((y) => y.id === x.id && y.evidence === x.evidence) === j)
    result.push({ text: marks.slice(a, b).join(''), marks: single })
  }
  return result
}
