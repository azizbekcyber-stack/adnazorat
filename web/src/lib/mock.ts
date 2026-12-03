// Namuna natijalar (models/namuna_natija.json nusxasi): FAQAT dev bayrog'i VITE_MOCK=1 bilan dinamik yuklanadi
// (lib/api.ts `mock()`); production build'da bu modul va src/mock/sample_* fayllari yo'q.
import sample from '../mock/sample_result.json'
import sampleImage from '../mock/sample_image.png'
import { SAMPLE_PREFIX } from './sampleId'
import type { Benchmark, Report, ChannelScan } from './types'

export { SAMPLE_PREFIX }

export const SAMPLES = {
  matn_tahlili: { label: 'Matn: QIZIL, 3 topilma', report: sample.matn_tahlili as unknown as Report },
  kanal_bilan: { label: "E'lonlar kanali, eslatma bilan", report: sample.kanal_bilan as unknown as Report },
  aksiya_muddati: { label: "Muddati o'tgan aksiya", report: sample.aksiya_muddati as unknown as Report },
  rasm_tahlili: { label: 'Banner rasmi (OCR)', report: sample.rasm_tahlili as unknown as Report },
  video_tahlili: { label: 'Video: vape reklamasi', report: sample.video_tahlili as unknown as Report },
} as const

export type SampleKey = keyof typeof SAMPLES

export const sampleChannel = sample.kanal_skaneri as unknown as ChannelScan
export const sampleBenchmark = sample.benchmark as unknown as Benchmark
export { sampleImage }

export function sampleReport(id: string): Report | null {
  if (!id.startsWith(SAMPLE_PREFIX)) return null
  const key = id.slice(SAMPLE_PREFIX.length) as SampleKey
  const n = SAMPLES[key]
  // Nusxa: tasdiqlash/rad etish namunani o'zgartirmasin.
  return n ? structuredClone({ ...n.report, id }) : null
}
