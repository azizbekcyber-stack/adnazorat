// Kuzatuv: tizim o'zi kuzatadigan manbalar (TV, Instagram, Telegram, YouTube, TikTok, sayt) va
// qoidabuzarlik topilganda inspektorga keladigan bildirishnomalar.
//
// Taklif qilingan API (backend'da hali yo'q):
//   GET  /api/monitoring/sources              -> KuzatuvManbasi[]
//   GET  /api/monitoring/alerts?holat&platforma&daraja -> { jami, oqilmagan, bildirishnomalar: BildirishnomaQator[] }
//   GET  /api/monitoring/alerts/{id}          -> Bildirishnoma
//   POST /api/monitoring/alerts/{id}  { holat?, oqilgan?, izoh? } -> Bildirishnoma
// Server javob bermasa (yoki endpoint yo'q bo'lsa), src/mock/monitoring.json dagi namunalar ishlatiladi.
// Namunadagi matnlar haqiqiy dvigateldan o'tgan: moddalar, iqtiboslar va jarimalar haqiqiy.

import type { Severity, Report } from './types'
import { SEVERITY_ORDER } from './format'
import { norm } from './law'

export type Platform = 'tv' | 'instagram' | 'telegram' | 'youtube' | 'tiktok' | 'sayt'
export type AlertStatus = 'yangi' | 'korilmoqda' | 'tasdiqlangan' | 'rad_etilgan' | 'bekor_qilindi' // bekor_qilindi: tizim (qoida o'zgardi)

export interface MonitoringSource {
  id: string
  platforma: Platform
  nomi: string
  handle: string | null
  havola: string | null
  auditoriya: number | null // obunachi; TV uchun null
  tur: string // meta.kanal_turlari kaliti
  faol: boolean
  oxirgi_tekshiruv: string
  tekshirilgan: number // 30 kunda tahlil qilingan material (Tarix'dagi tahlillar)
  qoidabuzarlik: number // inspektor tasdiqlagan bildirishnomalar (faqat shular "qoidabuzarlik")
  ochiq?: number // ochiq SARIQ/QIZIL: tekshiruv kutilmoqda
  ochiq_qizil?: number
  ochiq_sariq?: number
  bildirishnomasiz?: number // noaniq post: tahlilda SARIQ/QIZIL, bildirishnoma yo'q
  xato?: SourceErrorInfo | null // oxirgi xato, tushunarli shaklda (keyingi muvaffaqiyatli tekshiruvda tozalanadi)
  ehtimol?: number // yashirin reklama ehtimoli: to'lov faktini aniqlash kerak
  // Manbalarni boshqarish (server registri; namunada yo'q)
  username?: string
  nom?: string | null
  izoh?: string | null
  qoshgan?: string | null
  qoshilgan_vaqt?: string | null
  oxirgi_xato?: string | null
  til?: SourceLanguage // videolardagi nutq tili (ASR): aralash = har videoda aniqlanadi
  turi?: SourceKind // post tasnifi uchun: brend (o'z mahsuloti) | bloger | ommaviy_kanal
  bildirishnomalar?: number
}

export type SourceKind = 'brend' | 'bloger' | 'ommaviy_kanal'
export const SOURCE_KIND: Record<SourceKind, string> = { bloger: 'Bloger', brend: 'Brend', ommaviy_kanal: 'Ommaviy kanal' }

/** Post tasnifi (app/post_turi.py): reklama / oddiy / noaniq, sababi va dalili bilan. */
export type PostKind = 'reklama' | 'oddiy' | 'noaniq' | 'yashirin_reklama_ehtimoli'
export const NATIVE = 'yashirin_reklama_ehtimoli'
export const NATIVE_LABEL = 'Yashirin reklama ehtimoli'
export const NATIVE_TITLE = "Yashirin reklama ehtimoli — to'lov faktini aniqlash kerak"
export const POST_KIND: Record<PostKind, string> = {
  reklama: 'Reklama',
  noaniq: 'Noaniq',
  oddiy: 'Oddiy post',
  yashirin_reklama_ehtimoli: NATIVE_LABEL,
}
export const AD_FORMAT: Record<string, string> = {
  oz_mahsuloti: "o'z mahsuloti",
  homiylik_integratsiya: 'homiylik / integratsiya',
  hamkorlik_havola: 'hamkorlik havolasi',
}
export interface Classification {
  turi: PostKind
  reklama_shakli: string | null
  reklama_beruvchi: string | null
  // older alerts and rule re-evaluations may lack these (null): never assume they are there
  belgi_bor: boolean | null
  dalil?: string[] | null
  sabab: string
  ishonch?: number | null
  belgilar?: { belgi: string; iqtibos: string }[] | null
  manba?: 'llm' | 'qoidalar'
  manba_turi?: SourceKind
  muammolar?: string[]
  inspektor_turi?: 'reklama' | 'oddiy' | null
  llm_asl?: { turi: PostKind; sabab?: string | null } | null // qoida o'zgartirgan bo'lsa modelning asl javobi
  brend_qoidasi?: boolean // brendning o'z akkaunti: "noaniq" -> reklama / o'z mahsuloti
}
/** Tur yorlig'i. Noaniq tasnif, lekin tahlilda QIZIL/SARIQ: ziddiyatli ko'rinmasin — tushuntiriladi. */
export function kindLabel(kind: PostKind, level?: Severity | null): string {
  if (kind === 'noaniq' && (level === 'QIZIL' || level === 'SARIQ')) return `Noaniq tasnif · tahlilda ${level} — inspektor ko'rsin`
  return POST_KIND[kind]
}

/** Inspektor tuzatgan bo'lsa uning qarori, aks holda model tasnifi. */
export const effectiveKind = (t?: Classification | null): PostKind | null => (t ? (t.inspektor_turi ?? t.turi) : null)

export interface PlainPost {
  id: string
  vaqt: string
  platforma: Platform
  kanal: string
  post_id: string
  sana: string | null
  havola: string | null
  material_turi: Material['tur']
  tasnif: Classification
  kirish: { caption: string; ocr: string; transkript: string }
  inspektor_turi: 'reklama' | 'oddiy' | null
  qayta_tahlil?: { hisobot: string; daraja: Severity; bildirishnoma: string | null }
  hisobot?: { id: string; daraja: Severity } | null // noaniq: tahlil qilingan hisobot
  manba: MonitoringSource
  demo?: boolean
}

export type SourceLanguage = 'uz' | 'ru' | 'aralash'
export const SOURCE_LANGUAGE: Record<SourceLanguage, string> = { aralash: 'Aralash (aniqlanadi)', uz: "O'zbekcha", ru: 'Ruscha' }

export interface Material {
  tur: 'post' | 'story' | 'reels' | 'video' | 'efir' | 'banner'
  havola: string | null
  davomiylik_s?: number
  efir?: string // TV: efir vaqti, "19:42"
  korishlar?: number | null
  layklar?: number | null
  izohlar?: number | null
  boshlanish_s?: number // uzun videoda reklama qismi boshlanishi
  rasm?: string | null // kreativ yoki kadr: /api/monitoring/alerts/{id}/rasm. Matnli postda null
  rasm_shakli?: ImageShape
  video_qolda?: boolean // Instagram API video faylini bermadi: caption va muqova tekshirildi, video qo'lda yuklansin
  yuklash_xatosi?: string // video/muqova yuklanmadi: har urinish sababi bilan (HTTP status, timeout, ...)
}

export interface Alert {
  id: string
  yaratilgan: string
  holat: AlertStatus
  oqilgan: boolean
  izoh: string | null
  manba: MonitoringSource
  material: Material
  takroriy: number // shu manbaning oldingi bildirishnomalari (bekor qilingan va "Asossiz"lar sanalmaydi)
  hisobot: Report
  demo?: boolean // demo manbadan (DEMO_KANAL / DEMO_INSTAGRAM): haqiqiy qoidabuzarlik emas
  tahlil_rejimi?: string // "Claude" | "Lokal: <model>" | "Qoidalar" | "Qoidalar (zaxira)"
  tasnif?: Classification | null // kuzatuv posti tasnifi (eski bildirishnomalarda yo'q)
  ommaviy?: string | null // ommaviy tekshiruv id'si: shu tekshiruv topgan bildirishnoma
  tizim_sababi?: string | null // "Tizim tomonidan bekor qilindi (qoida vX): ..." (scripts/qayta_baholash.py)
  qayta_baholash?: { versiya: string; olib_tashlandi: string[]; sabab: string; vaqt: string } | null
  hisobot_tarixi?: ReportVersion[] // qayta tahlil: v1, v2, ... (eskilari o'chirilmaydi)
  toifa?: typeof NATIVE | null // yashirin reklama ehtimoli: daraja va jarima yo'q, to'lov fakti kutilmoqda
  tolov?: { tasdiqlandi: boolean; kim: string; vaqt: string; izoh: string | null } | null
  dalil_paketi?: EvidencePackage | null // video: klip, kadrlar, transkript, manifest (SHA-256)
  qamrov?: Reach | null // navbat tartibi uchun (xavf darajasini o'zgartirmaydi)
  asl_post?: { holat: 'bor' | 'ochirilgan' | 'nomalum'; tekshirildi: string } | null
  kanal?: string // manba username (inspektor tur tuzatishi uchun)
  post_id?: string
}

export interface AlertRow extends Omit<Alert, 'hisobot'> {
  daraja: Severity
  sarlavha: string
  moddalar: number[]
  topilmalar: number
  taxminlar?: number // tekshirilmagan LLM taxminlari (xavfga ta'sir qilmaydi)
  hisobot_id: string
  parchalar: string[] // reklamadagi qoidabuzar so'zlar (kartada ko'rinadi)
  matn_boshi: string // rasm bo'lmasa kartada matn ko'rsatiladi
}

export interface AlertFilter {
  holat?: AlertStatus | 'faol' | 'ehtimol' // faol = ochiq QIZIL/SARIQ; ehtimol = yashirin reklama ehtimoli
  platforma?: Platform
  daraja?: Severity
  q?: string // manba, sarlavha yoki matn bo'yicha qidiruv
  tur?: 'reklama' | 'noaniq' // post tasnifi (oddiy postlar alohida ro'yxatda)
}

export type SortOrder = 'yangi' | 'ogir' | 'auditoriya'

export const PLATFORM: Record<Platform, string> = {
  tv: 'Televizor',
  instagram: 'Instagram',
  telegram: 'Telegram',
  youtube: 'YouTube',
  tiktok: 'TikTok',
  sayt: 'Veb-sayt',
}

export const MATERIAL: Record<Material['tur'], string> = {
  post: 'Post',
  story: 'Story',
  reels: 'Reels',
  video: 'Video',
  efir: 'Efir rolik',
  banner: 'Banner',
}

export const ALERT_STATUS: Record<AlertStatus, string> = {
  yangi: 'Yangi',
  korilmoqda: "Ko'rib chiqilmoqda",
  tasdiqlangan: 'Qoidabuzarlik tasdiqlandi',
  rad_etilgan: 'Asossiz deb topildi',
  bekor_qilindi: 'Tizim bekor qildi',
}

export const ALERT_STATUS_CLASS: Record<AlertStatus, string> = {
  yangi: 'bg-brand-bg text-brand',
  korilmoqda: 'bg-sky-50 text-sky-800',
  tasdiqlangan: 'bg-slate-900 text-white',
  rad_etilgan: 'bg-slate-100 text-slate-500 line-through',
  bekor_qilindi: 'bg-slate-100 text-slate-500 line-through',
}

/** Topilmalar muhimlik tartibida: eng og'iri; tengida aniqrog'i (kam moddaga tayanadigani:
 *  "Energetik ichimlik", umumiy "aksiya taqiqi" emas). */
export function rank(h: Report) {
  return [...h.topilmalar].sort(
    (a, b) => SEVERITY_ORDER[b.daraja] - SEVERITY_ORDER[a.daraja] || a.moddalar.length - b.moddalar.length,
  )
}

/** Bildirishnoma sarlavhasi: eng muhim topilma nomi. */
export function title(h: Report): string {
  return rank(h)[0]?.nomi ?? 'Shubhali holat'
}

export function toRow(b: Alert): AlertRow {
  const { hisobot: h, ...remaining } = b
  return {
    ...remaining,
    daraja: h.daraja,
    sarlavha: title(h),
    moddalar: [...new Set(h.topilmalar.flatMap((t) => t.moddalar))].sort((a, b) => a - b),
    topilmalar: h.topilmalar.length,
    hisobot_id: h.id,
    parchalar: [...new Set(rank(h).flatMap((t) => t.parchalar.map((p) => p.matn)))].slice(0, 4),
    matn_boshi: h.matn.slice(0, 240),
  }
}

// ------------------------------------------------------------------ namuna (server yo'q bo'lsa)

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

/** story/reels tik, post kvadrat, efir/video yotiq (16:9), sayt banneri keng. */
export type ImageShape = 'tik' | 'kvadrat' | 'yotiq' | 'keng'

/** Material turidan rasm shakli (server bermasa). */
export function imageShape(m: Material): ImageShape {
  if (m.rasm_shakli) return m.rasm_shakli
  if (m.tur === 'story' || m.tur === 'reels') return 'tik'
  if (m.tur === 'banner') return 'keng'
  return m.tur === 'post' ? 'kvadrat' : 'yotiq'
}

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

async function sampleSources(): Promise<MonitoringSource[]> {
  const f = await loadSample()
  return f.manbalar.map(({ oxirgi_daqiqa, ...m }) => ({ ...m, oxirgi_tekshiruv: ago(oxirgi_daqiqa) }))
}

async function sampleAlerts(): Promise<Alert[]> {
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

// ------------------------------------------------------------------ server, zaxira bilan

/** Endpoint yo'q yoki server ishlamayapti: namunaga o'tamiz. Boshqa xato (500) ko'rsatiladi. */
async function fromServer<T>(url: string, init?: RequestInit): Promise<T | null> {
  let res: Response
  try {
    res = await fetch(url, init)
  } catch {
    return null
  }
  if ([404, 405, 502, 503, 504].includes(res.status)) return null
  if (!res.ok) throw new Error(`Server xatosi (${res.status})`)
  return (await res.json()) as T
}

const UPDATED_EVENT = 'kuzatuv:yangilandi'
const notify = () => window.dispatchEvent(new Event(UPDATED_EVENT))

/** Ochiq ish: inspektor hali qaror qilmagan SARIQ/QIZIL (server: app/stats.is_open bilan bir xil). */
export const isOpen = (b: { holat: AlertStatus; daraja: Severity; toifa?: string | null }) =>
  (b.holat === 'yangi' || b.holat === 'korilmoqda') && (b.daraja === 'QIZIL' || b.daraja === 'SARIQ') && b.toifa !== NATIVE

/** Yashirin reklama ehtimoli: to'lov faktini kutmoqda (server: app/stats.is_likely). QIZIL/SARIQ emas. */
export const isLikely = (b: { holat: AlertStatus; toifa?: string | null }) =>
  (b.holat === 'yangi' || b.holat === 'korilmoqda') && b.toifa === NATIVE

export function filterAlerts(rows: AlertRow[], f: AlertFilter) {
  return rows.filter(
    (b) =>
      (!f.holat || (f.holat === 'faol' ? isOpen(b) : f.holat === 'ehtimol' ? isLikely(b) : b.holat === f.holat)) &&
      (!f.platforma || b.manba.platforma === f.platforma) &&
      (!f.daraja || b.daraja === f.daraja) &&
      (!f.tur || effectiveKind(b.tasnif) === f.tur) &&
      (!f.q || norm([b.manba.nomi, b.manba.handle, b.sarlavha, b.matn_boshi, ...b.parchalar].join(' ')).includes(norm(f.q.trim()))),
  )
}

export function sortAlerts(rows: AlertRow[], s: SortOrder) {
  const q = [...rows]
  // QIZIL -> SARIQ, har biri ichida qamrov bo'yicha kamayish (qamrov tartibni o'zgartiradi, darajani emas)
  if (s === 'ogir') q.sort((a, b) => SEVERITY_ORDER[b.daraja] - SEVERITY_ORDER[a.daraja] || reachOf(b) - reachOf(a))
  if (s === 'auditoriya') q.sort((a, b) => reachOf(b) - reachOf(a))
  return q // 'yangi': serverdan kelgan tartib
}

/** Barcha sanoqlar bitta joyda (server: app/stats.case_counts). Bekor qilingan va "Asossiz" hech qayerda sanalmaydi. */
export interface CaseCounts {
  navbat: { ochiq: number; ochiq_qizil: number; ochiq_sariq: number; tasdiqlangan: number; ehtimol?: number }
  moddalar_7kun: { modda: number; shubha: number; tasdiqlangan: number }[]
}

export interface AlertList {
  bildirishnomalar: AlertRow[]
  sanoqlar: CaseCounts | null // namunada null
  namuna: boolean
}

/** Hamma bildirishnomalar (yangisi birinchi). Filtrlash sahifada: sonlar tablarda ham kerak. */
export async function getAlerts(): Promise<AlertList> {
  const s = await fromServer<{ bildirishnomalar: AlertRow[]; sanoqlar: CaseCounts }>('/api/monitoring/alerts?limit=200')
  const rows = s ? s.bildirishnomalar : (await sampleAlerts()).map(toRow)
  rows.sort((a, b) => b.yaratilgan.localeCompare(a.yaratilgan))
  return { bildirishnomalar: rows, sanoqlar: s?.sanoqlar ?? null, namuna: !s }
}

export async function getAlert(id: string): Promise<{ data: Alert | null; namuna: boolean }> {
  const s = await fromServer<Alert>(`/api/monitoring/alerts/${encodeURIComponent(id)}`)
  if (s) return { data: s, namuna: false }
  return { data: (await sampleAlerts()).find((b) => b.id === id) ?? null, namuna: true }
}

export async function getSources(): Promise<{ data: MonitoringSource[]; namuna: boolean }> {
  const s = await fromServer<MonitoringSource[]>('/api/monitoring/sources')
  return s ? { data: s, namuna: false } : { data: await sampleSources(), namuna: true }
}

/** Yashirin reklama ehtimoli: inspektor to'lov faktini aniqladi. Tasdiqlandi -> 18-modda (SARIQ, jarima bilan). */
export async function paymentDecision(b: Alert, confirmed: boolean, izoh: string | null): Promise<Alert> {
  const { key, name } = getAdmin()
  const res = await fetch(`/api/monitoring/alerts/${encodeURIComponent(b.id)}/tolov`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(key ? { Authorization: `Bearer ${key}` } : {}),
      ...(name ? { 'X-Admin-Ism': encodeURIComponent(name) } : {}),
    },
    body: JSON.stringify({ tasdiqlandi: confirmed, izoh }),
  })
  const d = (await res.json().catch(() => null)) as (Alert & { detail?: unknown }) | null
  if (!res.ok || !d) throw new Error(typeof d?.detail === 'string' ? d.detail : `Server xatosi (${res.status})`)
  notify()
  return d
}

/** "Video qo'lda yuklansin": ekrandan yozilgan (yoki yuklangan) video hisoboti bildirishnomaga keyingi versiya
 *  sifatida biriktiriladi; dalil paketi shu videodan yaratiladi. */
export async function attachVideo(alertId: string, reportId: string): Promise<Alert> {
  const { key, name } = getAdmin()
  const res = await fetch(`/api/monitoring/alerts/${encodeURIComponent(alertId)}/video`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(key ? { Authorization: `Bearer ${key}` } : {}),
      ...(name ? { 'X-Admin-Ism': encodeURIComponent(name) } : {}),
    },
    body: JSON.stringify({ hisobot_id: reportId }),
  })
  const d = (await res.json().catch(() => null)) as (Alert & { detail?: unknown }) | null
  if (!res.ok || !d) throw new Error(typeof d?.detail === 'string' ? d.detail : `Server xatosi (${res.status})`)
  notify()
  return d
}

/** Holat yoki o'qilganlikni o'zgartirish. Namunada brauzerda saqlanadi. */
export async function updateAlert(
  b: Alert,
  o: Partial<Pick<Alert, 'holat' | 'oqilgan' | 'izoh'>>,
  sample: boolean,
): Promise<Alert> {
  let result: Alert
  if (sample) {
    result = { ...b, ...o }
    const h = getStatuses()
    h[b.id] = { holat: result.holat, oqilgan: result.oqilgan, izoh: result.izoh }
    saveStatuses(h)
  } else {
    const s = await fromServer<Alert>(`/api/monitoring/alerts/${encodeURIComponent(b.id)}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(o),
    })
    if (!s) throw new Error("Server bilan aloqa yo'q")
    result = s
  }
  notify()
  return result
}

export async function markAllRead(rows: AlertRow[], sample: boolean) {
  const unread = rows.filter((q) => !q.oqilgan)
  if (sample) {
    const h = getStatuses()
    for (const q of unread) h[q.id] = { holat: q.holat, oqilgan: true, izoh: q.izoh }
    saveStatuses(h)
  } else {
    await Promise.all(
      unread.map((q) =>
        fromServer(`/api/monitoring/alerts/${encodeURIComponent(q.id)}`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ oqilgan: true }),
        }),
      ),
    )
  }
  notify()
}

/** GET /api/monitoring/status: kuzatuvchi ishlayaptimi, oxirgi va keyingi tekshiruv, oxirgi tekshiruv natijasi. */
/** Kuzatuv rejimi (serverda saqlanadi): qo'lda (standart, fon tekshiruvi yo'q) yoki avtomatik (har N daqiqa). */
export interface MonitorMode {
  rejim: 'qolda' | 'avtomatik'
  daqiqa: number
  ozgartirilgan: string | null
  kim: string | null
}

export interface MonitoringStatus {
  ishlayapti: boolean // avtomatik tsikl ishlayapti
  rejim?: MonitorMode
  oxirgi_tekshiruv: string | null
  keyingi: string | null
  interval_daqiqa: number
  xatolar: string[]
  oxirgi_natija?: { yangi_postlar: number; saralashdan_otdi: number; tahlil: number; bildirishnoma: number; xato: number }
  tekshirilmoqda?: boolean // hozir tekshiruv ketmoqda (tugma yoki davriy)
  jarayon?: {
    jami: number
    tayyor: number
    joriy: string | null
    har_manbadan: number | null
    toxtatilmoqda?: boolean // "To'xtatish" bosildi: joriy post tugashi kutilmoqda
    toxtatildi?: boolean // oxirgi tekshiruv oxirigacha bormadi
  }
  sekinlashuv?: number // Instagram sarfi 80% dan oshsa kuzatuv oralig'i shuncha marta uzaytirilgan
  instagram_api?: {
    foiz: number // X-App-Usage / X-Business-Use-Case-Usage eng kattasi
    cheklangan: boolean
    keyingi_urinish: string | null
    urinishlar: number
    sabab: string | null
    sekinlashuv: number
    saqlanadi?: string // cheklov holati qayerda (monitoring/ig_cheklov.json)
    oxirgi_sorovlar?: { vaqt: string; yol: string; natija: string; http: number | null; kod: number | null; ms: number | null }[]
  }
  ig_token?: {
    tekshirildi: string
    yaroqli: boolean | null
    muddatsiz?: boolean
    tugaydi?: string | null
    qolgan_kun?: number | null
    xato?: string
    ogohlantirish: boolean
  }
}

/** Manbaning oxirgi xatosi (server: monitoring.error_card): qisqa yozuv; to'liq matn faqat ⓘ ichida. */
export interface SourceErrorInfo {
  tur: 'chegara' | 'token' | 'topilmadi' | 'tarmoq' | 'boshqa'
  qisqa: string
  daraja: 'vaqtinchalik' | 'admin'
  vaqt: string | null
  toliq: string
  holat: string
}

/** Serverdan holat; server yo'q bo'lsa null (namuna raqami ko'rsatilmaydi). */
export const getMonitoringStatus = () => fromServer<MonitoringStatus>('/api/monitoring/status')

/** "Manbalarni tekshirish" tugmasi: har manbadan eng so'nggi `har` ta post, fonda. Bir post faqat bir marta
 *  tekshiriladi (server seen.json). Tekshiruv allaqachon ketayotgan bo'lsa xato (409) matni qaytadi. */
export const startScan = (perSource = 1) => scanRequest(`/api/monitoring/poll?limit=${perSource}&fon=true`)

/** Ketayotgan tekshiruvni to'xtatish: hozir tahlil qilinayotgan post tugaydi, qolganlari keyingi tekshiruvda. */
export const stopScan = () => scanRequest('/api/monitoring/poll/stop')

/** Kuzatuv rejimini o'zgartirish (audit logga yoziladi). */
export async function setMonitorMode(rejim: MonitorMode['rejim'], daqiqa?: number): Promise<MonitorMode> {
  const { key, name } = getAdmin()
  const res = await fetch('/api/monitoring/rejim', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(key ? { Authorization: `Bearer ${key}` } : {}),
      ...(name ? { 'X-Admin-Ism': encodeURIComponent(name) } : {}),
    },
    body: JSON.stringify({ rejim, ...(daqiqa ? { daqiqa } : {}) }),
  })
  const d = (await res.json().catch(() => null)) as (MonitorMode & { detail?: unknown }) | null
  if (!res.ok || !d) throw new Error(typeof d?.detail === 'string' ? d.detail : `Server xatosi (${res.status})`)
  return d
}

async function scanRequest(url: string): Promise<void> {
  const res = await fetch(url, { method: 'POST' })
  if (res.ok) {
    notify()
    return
  }
  let d: unknown = null
  try {
    d = await res.json()
  } catch {
    /* JSON emas */
  }
  const detail = (d as { detail?: unknown } | null)?.detail
  throw new Error(typeof detail === 'string' ? detail : `Server xatosi (${res.status})`)
}

/** Bildirishnomalar o'zgarganda (o'qildi, holat) chaqiriladi: sarlavhadagi qo'ng'iroqcha yangilanadi. */
export function onAlertsUpdated(fn: () => void) {
  window.addEventListener(UPDATED_EVENT, fn)
  return () => window.removeEventListener(UPDATED_EVENT, fn)
}

// ------------------------------------------------------------------ manbalarni boshqarish (admin)
// Serverda ADMIN_TOKEN bo'lsa, o'zgartirish shu kalit bilan (brauzerda saqlanadi); bo'lmasa kalitsiz. O'qish ochiq.

const ADMIN_KEY = 'ai17_admin_kalit'
const ADMIN_NAME = 'ai17_admin_ism'

export function getAdmin(): { key: string; name: string } {
  try {
    return { key: localStorage.getItem(ADMIN_KEY) ?? '', name: localStorage.getItem(ADMIN_NAME) ?? '' }
  } catch {
    return { key: '', name: '' }
  }
}

export const ADMIN_EVENT = 'ai17-admin'

export function saveAdmin(key: string, name: string) {
  try {
    localStorage.setItem(ADMIN_KEY, key)
    localStorage.setItem(ADMIN_NAME, name)
  } catch {
    /* saqlanmasa ham shu sessiyada ishlaydi */
  }
  window.dispatchEvent(new Event(ADMIN_EVENT))
}

export interface SourceResponse {
  manba: MonitoringSource
  ogohlantirish?: string | null
}

async function adminRequest(url: string, method: string, body?: unknown): Promise<SourceResponse> {
  const { key, name } = getAdmin()
  const res = await fetch(url, {
    method,
    headers: {
      'Content-Type': 'application/json',
      ...(key ? { Authorization: `Bearer ${key}` } : {}),
      ...(name ? { 'X-Admin-Ism': encodeURIComponent(name) } : {}),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  let data: unknown = null
  try {
    data = await res.json()
  } catch {
    /* javob JSON emas */
  }
  if (!res.ok) {
    const d = (data as { detail?: unknown } | null)?.detail
    throw new Error(typeof d === 'string' ? d : `Server xatosi (${res.status})`)
  }
  notify()
  return data as SourceResponse
}

export const addSource = (b: {
  platforma: 'telegram' | 'instagram'
  username: string
  izoh?: string
  til?: SourceLanguage
  turi?: SourceKind
}) =>
  adminRequest('/api/monitoring/sources', 'POST', { ...b, qoshgan: getAdmin().name || undefined })

export const updateSource = (
  id: string,
  o: { faol?: boolean; izoh?: string; nom?: string; til?: SourceLanguage; turi?: SourceKind },
) =>
  adminRequest(`/api/monitoring/sources/${encodeURIComponent(id)}`, 'PATCH', { ...o, qoshgan: getAdmin().name || undefined })

export const deleteSource = (id: string) => adminRequest(`/api/monitoring/sources/${encodeURIComponent(id)}`, 'DELETE')

// ------------------------------------------------------------------ post tasnifi: oddiy postlar va inspektor tuzatishi

/** "Oddiy postlar": tasnif bo'yicha reklama emas, tahlil qilinmagan (sababi bilan). Server yo'q bo'lsa bo'sh. */
export async function getPlainPosts(): Promise<PlainPost[]> {
  return (await fromServer<PlainPost[]>('/api/monitoring/posts?turi=oddiy&limit=200')) ?? []
}

/** Inspektor: "Bu reklama" / "Bu oddiy post". Audit logga va baholash to'plamiga yoziladi. */
export async function setPostKind(p: {
  platforma: Platform
  kanal: string
  post_id: string
  turi: 'reklama' | 'oddiy'
}): Promise<{ oldingi: string | null; yangi: string; tahlil: boolean }> {
  const { name } = getAdmin()
  const res = await fetch('/api/monitoring/posts/turi', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...(name ? { 'X-Admin-Ism': encodeURIComponent(name) } : {}) },
    body: JSON.stringify(p),
  })
  const d = (await res.json().catch(() => null)) as { detail?: unknown } | null
  if (!res.ok) throw new Error(typeof d?.detail === 'string' ? d.detail : `Server xatosi (${res.status})`)
  notify()
  return d as unknown as { oldingi: string | null; yangi: string; tahlil: boolean }
}

// Manbaning ishlari (server: app/stats.case_counts). Faqat tasdiqlangani "qoidabuzarlik".
export const openCases = (m: MonitoringSource) => m.ochiq ?? 0
export const openRed = (m: MonitoringSource) => m.ochiq_qizil ?? 0
export const openYellow = (m: MonitoringSource) => m.ochiq_sariq ?? 0

/** Tartib: avval ochiq QIZIL, keyin ochiq SARIQ, keyin tasdiqlangan. */
export function byOpenCases(a: MonitoringSource, b: MonitoringSource) {
  return (
    openRed(b) - openRed(a) ||
    openYellow(b) - openYellow(a) ||
    b.qoidabuzarlik - a.qoidabuzarlik ||
    a.nomi.localeCompare(b.nomi)
  )
}

/** Dalil paketi (server: app/evidence.py): post o'chirilsa ham qoladi. */
export interface EvidencePackage {
  yaratildi?: string
  xato?: string
  oraliq_s?: [number, number]
  oraliqlar_s?: [number, number][] // each quote's interval (an older package: just oraliq_s)
  klip_oraliq_s?: [number, number]
  manifest_sha256?: string
  olingan_vaqt_utc?: string | null
  asl_video?: { nom: string; sha256: string; bayt: number; saqlandi: boolean; izoh?: string }
  fayllar?: { nom: string; sha256: string; bayt: number }[]
}

/** Qamrov: post ko'rishlari (Instagram reels view_count, Telegram views), yo'q bo'lsa akkaunt obunachilari. */
export interface Reach {
  son: number | null
  turi: 'korishlar' | 'obunachilar' | null
  korishlar: number | null
  layklar: number | null
  izohlar: number | null
  obunachilar: number | null
  yangilandi?: string | null
}

export const reachOf = (b: { qamrov?: Reach | null; material: Material; manba: { auditoriya: number | null } }) =>
  b.qamrov?.son ?? b.material.korishlar ?? b.manba.auditoriya ?? 0

export const evidenceZip = (id: string) => `/api/monitoring/alerts/${encodeURIComponent(id)}/dalil.zip`
export const DELETED_NOTE = "Asl post o'chirilgan · dalil arxivda saqlangan"

/** Bildirishnoma hisobotining bitta versiyasi (server: Monitor.report_history). */
export interface ReportVersion {
  versiya: number
  hisobot_id: string
  sana: string
  qoidalar: string // "v5 (2026-12-03)"; versiyasiz eski hisobot: "v4"
  daraja: Severity | null
  joriy: boolean
}

/** Admin: Instagram API cheklovini (backoff) tiklash; audit logga yoziladi. -> yangi holat. */
export async function resetIgLimit(): Promise<NonNullable<MonitoringStatus['instagram_api']>> {
  const { key, name } = getAdmin()
  const res = await fetch('/api/monitoring/ig-cheklov/tiklash', {
    method: 'POST',
    headers: { ...(key ? { Authorization: `Bearer ${key}` } : {}), ...(name ? { 'X-Admin-Ism': encodeURIComponent(name) } : {}) },
  })
  const d = (await res.json().catch(() => null)) as (NonNullable<MonitoringStatus['instagram_api']> & { detail?: unknown }) | null
  if (!res.ok || !d) throw new Error(typeof d?.detail === 'string' ? d.detail : `Server xatosi (${res.status})`)
  notify()
  return d
}
