// Matnni topilma parchalari bo'yicha bo'laklarga ajratish.
// start/end Python belgi tartibi: JS'da emoji 2 ta UTF-16 birlik, shuning uchun Array.from (docs/14, 6-bo'lim).
import { DARAJA_TARTIB } from './format'
import type { Daraja, Hisobot } from './types'

export interface Belgi {
  /** Topilma (T1) yoki eslatma id si */
  id: string
  /** null: eslatma (kulrang) */
  daraja: Daraja | null
  /** true: "missing" topilmaning dalili (qoida nega qo'llandi), parchaning o'zi emas */
  dalil: boolean
}

export interface Bolak {
  matn: string
  belgilar: Belgi[]
}

function og_irlik(b: Belgi): number {
  return (b.daraja ? DARAJA_TARTIB[b.daraja] * 2 : 0) + (b.dalil ? 0 : 1)
}

/** Bo'lakning asosiy belgisi: eng og'ir daraja, keyin to'g'ridan-to'g'ri parcha. */
export function asosiy(belgilar: Belgi[]): Belgi | null {
  return belgilar.reduce<Belgi | null>((a, b) => (a === null || og_irlik(b) > og_irlik(a) ? b : a), null)
}

export function bolaklarga(h: Hisobot): Bolak[] {
  const belgilar = Array.from(h.matn)
  const n = belgilar.length
  const oraliqlar: { start: number; end: number; belgi: Belgi }[] = []

  for (const t of h.topilmalar) {
    for (const p of t.parchalar) oraliqlar.push({ ...p, belgi: { id: t.id, daraja: t.daraja, dalil: false } })
    for (const p of t.dalil) oraliqlar.push({ ...p, belgi: { id: t.id, daraja: t.daraja, dalil: true } })
  }
  for (const e of h.eslatmalar) {
    for (const p of e.parchalar) oraliqlar.push({ ...p, belgi: { id: e.id, daraja: null, dalil: false } })
  }

  const chegaralar = new Set([0, n])
  for (const o of oraliqlar) {
    chegaralar.add(Math.max(0, Math.min(n, o.start)))
    chegaralar.add(Math.max(0, Math.min(n, o.end)))
  }
  const nuqtalar = [...chegaralar].sort((a, b) => a - b)

  const natija: Bolak[] = []
  for (let i = 0; i < nuqtalar.length - 1; i++) {
    const [a, b] = [nuqtalar[i], nuqtalar[i + 1]]
    if (a === b) continue
    const ustida = oraliqlar.filter((o) => o.start <= a && o.end >= b).map((o) => o.belgi)
    // Bir topilma bir bo'lakda bir marta.
    const yagona = ustida.filter((x, j) => ustida.findIndex((y) => y.id === x.id && y.dalil === x.dalil) === j)
    natija.push({ matn: belgilar.slice(a, b).join(''), belgilar: yagona })
  }
  return natija
}
