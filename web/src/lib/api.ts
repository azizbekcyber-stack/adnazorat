// Server bilan aloqa. Faqat nisbiy manzil (/api/...): dev'da Vite proxy, demo'da server web/dist ni o'zi beradi.
import { apiFetch, isUnavailable, MOCK } from './connection'
import { sampleMeta, type Meta } from './metaFallback'
import { SAMPLE_PREFIX } from './sampleId'
import type { Benchmark, Severity, Health, Report, ChannelScan, Decision, DecisionStatus, HistoryRow, VideoJob } from './types'

export class ApiError extends Error {
  status: number
  constructor(message: string, status = 0) {
    super(message)
    this.status = status
  }
}

export async function request<T>(url: string, init?: RequestInit): Promise<T> {
  let res: Response
  try {
    res = await apiFetch(url, init) // 10 s timeout; the connection state (banner, reconnect) is kept there
  } catch (e) {
    if (isUnavailable(e)) throw new ApiError("Server bilan aloqa yo'q. Server ishga tushganini tekshiring.")
    throw e
  }
  if (!res.ok) {
    let detail: unknown = null
    try {
      detail = (await res.json()).detail
    } catch {
      /* javob JSON emas */
    }
    // detail matn bo'lsa o'zbekcha, shundayligicha; ro'yxat bo'lsa maydon to'ldirilmagan.
    if (typeof detail === 'string') throw new ApiError(detail, res.status)
    if (Array.isArray(detail)) throw new ApiError("Ma'lumot to'liq emas", res.status)
    if (res.status === 502 || res.status === 504) throw new ApiError("Server bilan aloqa yo'q. Server ishga tushganini tekshiring.", res.status)
    throw new ApiError(`Server xatosi (${res.status})`, res.status)
  }
  return (await res.json()) as T
}

export const json = (body: unknown): RequestInit => ({
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
})

function query(p: Record<string, string | number | null | undefined>) {
  const q = new URLSearchParams()
  for (const [k, v] of Object.entries(p)) if (v !== undefined && v !== null && v !== '') q.set(k, String(v))
  const s = q.toString()
  return s ? `?${s}` : ''
}

// ------------------------------------------------------------------ tizim

export const health = () => request<Health>('/api/health')

let metaCache: Promise<Meta> | null = null

/** Ro'yxatlar va nomlar. Server ishlamasa, knowledge/*.yaml dan olingan nusxa. */
export function getMeta(): Promise<Meta> {
  metaCache ??= request<Meta>('/api/meta').catch(() => {
    metaCache = null // keyingi safar yana urinib ko'riladi
    return sampleMeta
  })
  return metaCache
}

/** Namuna moduli faqat VITE_MOCK=1 da yuklanadi (production build'da yo'q). */
const mock = () => (import.meta.env.VITE_MOCK === '1' ? import('./mock') : Promise.reject(new Error('namuna faqat VITE_MOCK=1 da')))

/** Benchmark; namuna o'lchov faqat VITE_MOCK=1 da (aks holda xato: sahifa oxirgi ma'lumotni saqlaydi). */
export async function getBenchmark(): Promise<{ data: Benchmark; namuna: boolean }> {
  try {
    return { data: await request<Benchmark>('/api/benchmark'), namuna: false }
  } catch (e) {
    if (!MOCK) throw e
    return { data: (await mock()).sampleBenchmark, namuna: true }
  }
}

// ------------------------------------------------------------------ tahlil

export interface Extra {
  manba_turi?: string
  kanal?: string
  sana?: string
  havola?: string
}

export async function analyzeText(text: string, q: Extra): Promise<Report> {
  return saveToHistory(await request<Report>('/api/analyze/text', json({ matn: text, ...head(q) })))
}

export async function analyzeImage(file: File, q: Extra & { izoh_matn?: string }): Promise<Report> {
  const res = await request<Report>(`/api/analyze/image${query({ ...q })}`, {
    method: 'POST',
    headers: { 'Content-Type': file.type },
    body: file,
  })
  return saveToHistory(res)
}

/** Video fon vazifasi sifatida: server bosqichlarni aytib turadi (kadrlar, nutq, reklama qismlari, tahlil). */
export async function analyzeVideo(
  file: File,
  q: Extra & { izoh_matn?: string },
  stage?: (text: string) => void,
): Promise<Report> {
  let job: VideoJob
  try {
    job = await request<VideoJob>(`/api/analyze/video${query({ ...q, fayl_nomi: file.name, fon: 'true' })}`, {
      method: 'POST',
      headers: { 'Content-Type': file.type || 'video/mp4' },
      body: file,
    })
  } catch (e) {
    if (e instanceof ApiError && (e.status === 404 || e.status === 405))
      throw new ApiError("Video tahlili serverda hali yoqilmagan. Hozircha videodan skrinshot olib, Rasm orqali tekshiring.", e.status)
    throw e
  }
  const started = Date.now()
  while (job.holat !== 'tayyor' && job.holat !== 'xato') {
    stage?.(job.bosqich)
    if (Date.now() - started > 15 * 60 * 1000) throw new ApiError('Video tahlili juda uzoq davom etdi')
    await new Promise((r) => setTimeout(r, 800))
    job = await request<VideoJob>(`/api/vazifa/${encodeURIComponent(job.id)}`)
  }
  if (job.holat === 'xato' || !job.natija) throw new ApiError(job.xato ?? 'Video tahlil qilinmadi', job.xato_kodi ?? 0)
  return saveToHistory(job.natija)
}

export async function analyzeUrl(link: string): Promise<Report> {
  return saveToHistory(await request<Report>('/api/analyze/url', json({ havola: link })))
}

function head(q: Extra) {
  return Object.fromEntries(Object.entries(q).filter(([, v]) => v !== undefined && v !== ''))
}

// ------------------------------------------------------------------ hisobot

export async function getReport(id: string): Promise<Report> {
  if (isSample(id)) {
    if (!MOCK) throw new ApiError("Namuna hisobotlar faqat namuna rejimida (VITE_MOCK=1)", 404)
    const m = await mock()
    const sample = m.sampleReport(id) ?? (await (await (import.meta.env.VITE_MOCK === '1' ? import('./monitoringMock') : Promise.reject(new Error('namuna faqat VITE_MOCK=1 da')))).monitoringReport(id))
    if (sample) return sample
    throw new ApiError('Namuna topilmadi', 404)
  }
  return request<Report>(`/api/reports/${encodeURIComponent(id)}`)
}

export async function submitDecision(report: Report, finding: string, decision: Decision, note?: string): Promise<Report> {
  if (isSample(report.id)) {
    // Namuna: server yo'q, qarorni faqat ekranda saqlaymiz.
    const record = { topilma: finding, qaror: decision, izoh: note ?? null, vaqt: new Date().toISOString() }
    return { ...report, korib_chiqish: [...report.korib_chiqish, record] }
  }
  // Server javobi: {hisobot: id, korib_chiqish: [...]}
  const response = await request<{ hisobot: string; korib_chiqish: Report['korib_chiqish'] }>(
    `/api/reports/${encodeURIComponent(report.id)}/review`,
    json({ topilma: finding, qaror: decision, izoh: note || null }),
  )
  const fresh = { ...report, korib_chiqish: response.korib_chiqish }
  saveToHistory(fresh)
  return fresh
}

export const isSample = (id: string) => id.startsWith(SAMPLE_PREFIX)

export const pdfUrl = (id: string) => `/api/reports/${encodeURIComponent(id)}/pdf`
export const htmlUrl = (id: string) => `/api/reports/${encodeURIComponent(id)}/html`
let sampleImage = '' // VITE_MOCK=1 only
if (MOCK) void mock().then((m) => (sampleImage = m.sampleImage))
export const imageUrl = (id: string) => (isSample(id) ? sampleImage : `/api/reports/${encodeURIComponent(id)}/rasm`)

// ------------------------------------------------------------------ tahlillar tarixi

export interface HistoryFilter {
  daraja?: string
  kirish_turi?: string
  dan?: string
  gacha?: string
  qaror?: string // korilmagan | tasdiqlangan | rad_etilgan
}

const HISTORY_KEY = 'ai17_tarix'

export function decisionStatus(k: Report['korib_chiqish']): DecisionStatus {
  if (!k.length) return 'korilmagan'
  // Har bir topilma bo'yicha oxirgi qaror.
  const last = new Map(k.map((x) => [x.topilma, x.qaror]))
  return [...last.values()].some((q) => q === 'tasdiqlash') ? 'tasdiqlangan' : 'rad_etilgan'
}

function toRow(h: Report): HistoryRow {
  return {
    id: h.id,
    yaratilgan: h.yaratilgan,
    kirish_turi: h.kirish_turi,
    daraja: h.daraja,
    kategoriya: h.kategoriya,
    matn: h.matn.slice(0, 160),
    topilmalar: h.topilmalar.length,
    holat: decisionStatus(h.korib_chiqish),
    kanal: h.kanal,
  }
}

function localHistory(): HistoryRow[] {
  try {
    return JSON.parse(localStorage.getItem(HISTORY_KEY) ?? '[]') as HistoryRow[]
  } catch {
    return []
  }
}

/** Shu brauzerda qilingan tekshiruvlar: server ro'yxati ishlamasa zaxira. */
function saveToHistory(h: Report): Report {
  try {
    const q = toRow(h)
    const list = [q, ...localHistory().filter((x) => x.id !== h.id)].slice(0, 300)
    localStorage.setItem(HISTORY_KEY, JSON.stringify(list))
  } catch {
    /* localStorage yopiq */
  }
  return h
}

/** Server qatorini bir xil shaklga keltirish (maydon nomlari biroz farq qilishi mumkin). */
function normRow(r: Record<string, unknown>): HistoryRow {
  const k = (r.korib_chiqish as Report['korib_chiqish'] | undefined) ?? null
  const rawStatus = String(r.holat ?? r.qaror_holati ?? r.qaror ?? '')
  const status: DecisionStatus = /tasdiq/.test(rawStatus)
    ? 'tasdiqlangan'
    : /rad/.test(rawStatus)
      ? 'rad_etilgan'
      : k
        ? decisionStatus(k)
        : 'korilmagan'
  const t = r.topilmalar ?? r.topilmalar_soni
  return {
    id: String(r.id),
    yaratilgan: String(r.yaratilgan ?? ''),
    kirish_turi: String(r.kirish_turi ?? ''),
    daraja: (r.daraja as Severity) ?? 'YASHIL',
    kategoriya: String(r.kategoriya ?? ''),
    matn: String(r.matn_boshi ?? r.matn ?? ''),
    topilmalar: Array.isArray(t) ? t.length : Number(t ?? 0),
    holat: status,
    kanal: (r.kanal as string | null) ?? null,
  }
}

function localFilter(q: HistoryRow[], f: HistoryFilter) {
  return q.filter(
    (x) =>
      (!f.daraja || x.daraja === f.daraja) &&
      (!f.kirish_turi || x.kirish_turi === f.kirish_turi) &&
      (!f.qaror || x.holat === f.qaror) &&
      (!f.dan || x.yaratilgan.slice(0, 10) >= f.dan) &&
      (!f.gacha || x.yaratilgan.slice(0, 10) <= f.gacha),
  )
}

export async function getHistory(
  f: HistoryFilter,
  limit: number,
  offset: number,
): Promise<{ qatorlar: HistoryRow[]; jami: number | null; manba: 'server' | 'brauzer' }> {
  try {
    const response = await request<unknown>(`/api/reports${query({ ...f, limit, offset })}`)
    const obj = (Array.isArray(response) ? { r: response } : response) as Record<string, unknown>
    const list = (Array.isArray(response)
      ? response
      : (obj.tahlillar ?? obj.hisobotlar ?? obj.natija ?? obj.qatorlar ?? obj.items ?? [])) as Record<string, unknown>[]
    const total = typeof obj.jami === 'number' ? obj.jami : typeof obj.total === 'number' ? obj.total : null
    return { qatorlar: list.map(normRow), jami: total, manba: 'server' }
  } catch (e) {
    // The server does not answer: the page keeps what it shows (banner, reconnect), never another list.
    if (e instanceof ApiError && !e.status) throw e
    // Endpoint hali yo'q (eski server): shu brauzerdagi tekshiruvlar.
    if (e instanceof ApiError && e.status !== 404 && e.status !== 405) throw e
    const all = localFilter(localHistory(), f)
    return { qatorlar: all.slice(offset, offset + limit), jami: all.length, manba: 'brauzer' }
  }
}

// ------------------------------------------------------------------ kanal skaneri

export const startChannelScan = (channel: string, limit: number, source: string) =>
  request<ChannelScan>('/api/channels/scan', json({ kanal: channel, limit, manba: source }))

export const getChannelScan = (id: string) => request<ChannelScan>(`/api/channels/${encodeURIComponent(id)}`)
