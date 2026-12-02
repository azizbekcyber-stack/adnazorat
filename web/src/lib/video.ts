// Video kadrlari va "Claude o'qidi" belgisi (docs/14, 5-bo'lim).
import { isNamuna } from './api'
import type { Hisobot, Topilma } from './types'

export interface Kadr {
  indeks: number
  vaqt_s: number
  rasm: string | null // namunada server yo'q: rasm ham yo'q
  topilmalar: string[]
}

export function kadrRasmi(h: Hisobot, indeks: number, belgilangan = true): string | null {
  if (isNamuna(h.id)) return null
  return `/api/reports/${encodeURIComponent(h.id)}/kadr/${indeks}${belgilangan ? '?belgilangan=1' : ''}`
}

export function videoKadrlari(h: Hisobot): Kadr[] {
  return (h.video?.kadrlar ?? []).map((k) => ({
    indeks: k.indeks,
    vaqt_s: k.vaqt_s,
    rasm: kadrRasmi(h, k.indeks),
    topilmalar: h.topilmalar.filter((t) => t.kadrlar?.some((x) => x.indeks === k.indeks)).map((t) => t.id),
  }))
}

/** Topilma videoning qaysi soniyalarida ko'ringan. */
export const kadrVaqtlari = (t: Topilma): number[] => (t.kadrlar ?? []).map((k) => k.vaqt_s)

export const claudeOqidi = (h: Hisobot): boolean => h.ocr?.claude_oqidi === true
