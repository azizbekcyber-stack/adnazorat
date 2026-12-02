// Server ishlamaganda: models/namuna_natija.json dagi haqiqiy javoblar (nusxasi src/mock/ da).
import namuna from '../mock/namuna_natija.json'
import metaJson from '../mock/meta.json'
import namunaRasm from '../mock/namuna_rasm.png'
import type { Benchmark, Hisobot, KanalSkaner } from './types'

export interface Meta {
  qoidalar: { id: string; nomi: string; moddalar: number[]; daraja: string | null }[]
  kategoriyalar: { id: string; nomi: string }[]
  kanal_turlari: Record<string, string>
  manba_turlari: string[]
  darajalar: string[]
  ogohlantirish: string
}

/** Namunaning id si: `namuna-<kalit>`. Shunda URL'dan namunani serverdagi hisobotdan ajratamiz. */
export const NAMUNA_PREFIX = 'namuna-'

export const NAMUNALAR = {
  matn_tahlili: { nomi: 'Matn: QIZIL, 3 topilma', hisobot: namuna.matn_tahlili as unknown as Hisobot },
  kanal_bilan: { nomi: "E'lonlar kanali, eslatma bilan", hisobot: namuna.kanal_bilan as unknown as Hisobot },
  aksiya_muddati: { nomi: "Muddati o'tgan aksiya", hisobot: namuna.aksiya_muddati as unknown as Hisobot },
  rasm_tahlili: { nomi: 'Banner rasmi (OCR)', hisobot: namuna.rasm_tahlili as unknown as Hisobot },
  video_tahlili: { nomi: 'Video: vape reklamasi', hisobot: namuna.video_tahlili as unknown as Hisobot },
} as const

export type NamunaKalit = keyof typeof NAMUNALAR

export const namunaKanal = namuna.kanal_skaneri as unknown as KanalSkaner
export const namunaBenchmark = namuna.benchmark as unknown as Benchmark
export const namunaMeta = metaJson as Meta
export { namunaRasm }

export function namunaHisobot(id: string): Hisobot | null {
  if (!id.startsWith(NAMUNA_PREFIX)) return null
  const kalit = id.slice(NAMUNA_PREFIX.length) as NamunaKalit
  const n = NAMUNALAR[kalit]
  // Nusxa: tasdiqlash/rad etish namunani o'zgartirmasin.
  return n ? structuredClone({ ...n.hisobot, id }) : null
}
