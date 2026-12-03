// Namuna (soxta) kuzatuv ma'lumoti: FAQAT dev bayrog'i VITE_MOCK=1 bilan dinamik yuklanadi (lib/monitoring.ts
// `mock()`); production build'da bu modul va src/mock/monitoring* fayllari yo'q (scripts/smoke.mjs tekshiradi).
// Namunadagi matnlar haqiqiy dvigateldan o'tgan, lekin manbalar va brendlar to'qima.
import type { Report } from './types'
import { toRow, type Alert, type AlertStatus, type Material, type MonitoringSource } from './monitoring'


interface SampleFile {
  manbalar: (Omit<MonitoringSource, 'oxirgi_tekshiruv'> & { oxirgi_daqiqa: number })[]
  bildirishnomalar: {
    id: string
    daqiqa_oldin: number
    holat: AlertStatus
    izoh: string | null
    manba: string
    material: Material
    takroriy: number
    hisobot: Report
  }[]
}

type Statuses = Record<string, { holat: AlertStatus; oqilgan: boolean; izoh: string | null }>
const STORAGE_KEY = 'ai17_kuzatuv'
// Vaqtlar sahifa ochilgan paytga nisbatan: demo'da "12 daqiqa oldin" doim yangi ko'rinadi.
const NOW = Date.now()
const ago = (minutes: number) => new Date(NOW - minutes * 60_000).toISOString()

// Namunaviy kreativlar (to'qima brendlar): src/mock/monitoring/<id>.svg
const IMAGES = import.meta.glob<string>('../mock/monitoring/*.svg', { eager: true, query: '?url', import: 'default' })
const sampleImage = (id: string) => IMAGES[`../mock/monitoring/${id}.svg`] ?? null

let sampleCache: Promise<SampleFile> | null = null
const loadSample = () => (sampleCache ??= import('../mock/monitoring.json').then((m) => m.default as unknown as SampleFile))

function getStatuses(): Statuses {
  try {
    return JSON.parse(localStorage.getItem(STORAGE_KEY) ?? '{}') as Statuses
  } catch {
    return {}
  }
}

function saveStatuses(h: Statuses) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(h))
  } catch {
    /* saqlanmasa ham sahifa ishlaydi */
  }
}

export async function sampleSources(): Promise<MonitoringSource[]> {
  const f = await loadSample()
  return f.manbalar.map(({ oxirgi_daqiqa, ...m }) => ({ ...m, oxirgi_tekshiruv: ago(oxirgi_daqiqa) }))
}

export async function sampleAlerts(): Promise<Alert[]> {
  const f = await loadSample()
  const sources = await sampleSources()
  const statuses = getStatuses()
  // daqiqa_oldin < 0: sahifa ochilgandan keyin "keladi" (demo'da kuzatuv jonli ishlayotgani ko'rinadi).
  const now = Date.now()
  return f.bildirishnomalar.filter((b) => NOW - b.daqiqa_oldin * 60_000 <= now).map((b) => {
    const s = statuses[b.id]
    const created = ago(b.daqiqa_oldin)
    return {
      id: b.id,
      yaratilgan: created,
      holat: s?.holat ?? b.holat,
      oqilgan: s?.oqilgan ?? b.holat !== 'yangi',
      izoh: s?.izoh !== undefined ? s.izoh : b.izoh,
      manba: sources.find((m) => m.id === b.manba)!,
      material: { ...b.material, rasm: sampleImage(b.id) },
      takroriy: b.takroriy,
      hisobot: { ...structuredClone(b.hisobot), yaratilgan: created, dalil: { ...b.hisobot.dalil, olingan_vaqt: created } },
    }
  })
}

/** Natija sahifasi namunadagi hisobotni ochishi uchun (`namuna-kz-001`). */
export async function monitoringReport(id: string): Promise<Report | null> {
  const b = (await sampleAlerts()).find((x) => x.hisobot.id === id)
  return b ? b.hisobot : null
}


export function saveStatus(id: string, v: { holat: AlertStatus; oqilgan: boolean; izoh: string | null }) {
  const h = getStatuses()
  h[id] = v
  saveStatuses(h)
}

export { toRow }
