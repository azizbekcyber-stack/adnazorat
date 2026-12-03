// Video kadrlari va "Claude o'qidi" belgisi (docs/14, 5-bo'lim).
import { isSample } from './api'
import type { Report, Finding } from './types'

export interface Frame {
  index: number
  timeS: number
  image: string | null // namunada server yo'q: rasm ham yo'q
  findingIds: string[]
}

export function frameImage(h: Report, index: number, marked = true): string | null {
  if (isSample(h.id)) return null
  return `/api/reports/${encodeURIComponent(h.id)}/kadr/${index}${marked ? '?belgilangan=1' : ''}`
}

export function videoFrames(h: Report): Frame[] {
  return (h.video?.kadrlar ?? []).map((k) => ({
    index: k.indeks,
    timeS: k.vaqt_s,
    image: frameImage(h, k.indeks),
    findingIds: h.topilmalar.filter((t) => t.kadrlar?.some((x) => x.indeks === k.indeks)).map((t) => t.id),
  }))
}

/** Topilma videoning qaysi soniyalarida ko'ringan. */
export const frameTimes = (t: Finding): number[] => (t.kadrlar ?? []).map((k) => k.vaqt_s)

export const claudeRead = (h: Report): boolean => h.ocr?.claude_oqidi === true
