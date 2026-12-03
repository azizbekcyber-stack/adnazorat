// Kuzatuv: tizim o'zi kuzatadigan manbalar (TV, Instagram, Telegram, YouTube, TikTok, sayt) va
// qoidabuzarlik topilganda inspektorga keladigan bildirishnomalar.
//
// Taklif qilingan API (backend'da hali yo'q):
//   GET  /api/monitoring/sources              -> KuzatuvManbasi[]
//   GET  /api/monitoring/alerts?holat&platforma&daraja -> { jami, oqilmagan, bildirishnomalar: BildirishnomaQator[] }
//   GET  /api/monitoring/alerts/{id}          -> Bildirishnoma
//   POST /api/monitoring/alerts/{id}  { holat?, oqilgan?, izoh? } -> Bildirishnoma
// Server javob bermasa (yoki endpoint yo'q bo'lsa), src/mock/kuzatuv.json dagi namunalar ishlatiladi.
// Namunadagi matnlar haqiqiy dvigateldan o'tgan: moddalar, iqtiboslar va jarimalar haqiqiy.

import type { Daraja, Hisobot } from './types'
import { DARAJA_TARTIB } from './format'
import { norm } from './qonun'

export type Platforma = 'tv' | 'instagram' | 'telegram' | 'youtube' | 'tiktok' | 'sayt'
export type BHolat = 'yangi' | 'korilmoqda' | 'tasdiqlangan' | 'rad_etilgan'

export interface KuzatuvManbasi {
  id: string
  platforma: Platforma
  nomi: string
  handle: string | null
  havola: string | null
  auditoriya: number | null // obunachi; TV uchun null
  tur: string // meta.kanal_turlari kaliti
  faol: boolean
  oxirgi_tekshiruv: string
  tekshirilgan: number // 30 kunda tekshirilgan material
  qoidabuzarlik: number // 30 kunda
  // Manbalarni boshqarish (server registri; namunada yo'q)
  username?: string
  nom?: string | null
  izoh?: string | null
  qoshgan?: string | null
  qoshilgan_vaqt?: string | null
  oxirgi_xato?: string | null
  til?: ManbaTili // videolardagi nutq tili (ASR): aralash = har videoda aniqlanadi
  turi?: ManbaTuri // post tasnifi uchun: brend (o'z mahsuloti) | bloger | ommaviy_kanal
  bildirishnomalar?: number
}

export type ManbaTuri = 'brend' | 'bloger' | 'ommaviy_kanal'
export const MANBA_TURI: Record<ManbaTuri, string> = { bloger: 'Bloger', brend: 'Brend', ommaviy_kanal: 'Ommaviy kanal' }

/** Post tasnifi (app/post_turi.py): reklama / oddiy / noaniq, sababi va dalili bilan. */
export type PostTuri = 'reklama' | 'oddiy' | 'noaniq'
export const POST_TURI: Record<PostTuri, string> = { reklama: 'Reklama', noaniq: 'Noaniq', oddiy: 'Oddiy post' }
export const REKLAMA_SHAKLI: Record<string, string> = {
  oz_mahsuloti: "o'z mahsuloti",
  homiylik_integratsiya: 'homiylik / integratsiya',
  hamkorlik_havola: 'hamkorlik havolasi',
}
export interface Tasnif {
  turi: PostTuri
  reklama_shakli: string | null
  reklama_beruvchi: string | null
  belgi_bor: boolean
  dalil: string[]
  sabab: string
  ishonch: number
  belgilar?: { belgi: string; iqtibos: string }[]
  manba?: 'llm' | 'qoidalar'
  manba_turi?: ManbaTuri
  muammolar?: string[]
  inspektor_turi?: 'reklama' | 'oddiy' | null
}
/** Inspektor tuzatgan bo'lsa uning qarori, aks holda model tasnifi. */
export const amaldagiTur = (t?: Tasnif | null): PostTuri | null => (t ? (t.inspektor_turi ?? t.turi) : null)

export interface OddiyPost {
  id: string
  vaqt: string
  platforma: Platforma
  kanal: string
  post_id: string
  sana: string | null
  havola: string | null
  material_turi: Material['tur']
  tasnif: Tasnif
  kirish: { caption: string; ocr: string; transkript: string }
  inspektor_turi: 'reklama' | 'oddiy' | null
  qayta_tahlil?: { hisobot: string; daraja: Daraja; bildirishnoma: string | null }
  manba: KuzatuvManbasi
  demo?: boolean
}

export type ManbaTili = 'uz' | 'ru' | 'aralash'
export const MANBA_TILI: Record<ManbaTili, string> = { aralash: 'Aralash (aniqlanadi)', uz: "O'zbekcha", ru: 'Ruscha' }

export interface Material {
  tur: 'post' | 'story' | 'reels' | 'video' | 'efir' | 'banner'
  havola: string | null
  davomiylik_s?: number
  efir?: string // TV: efir vaqti, "19:42"
  korishlar?: number | null
  boshlanish_s?: number // uzun videoda reklama qismi boshlanishi
  rasm?: string | null // kreativ yoki kadr: /api/monitoring/alerts/{id}/rasm. Matnli postda null
  rasm_shakli?: RasmShakli
  video_qolda?: boolean // Instagram API video faylini bermadi: caption va muqova tekshirildi, video qo'lda yuklansin
  yuklash_xatosi?: string // video/muqova yuklanmadi: har urinish sababi bilan (HTTP status, timeout, ...)
}

export interface Bildirishnoma {
  id: string
  yaratilgan: string
  holat: BHolat
  oqilgan: boolean
  izoh: string | null
  manba: KuzatuvManbasi
  material: Material
  takroriy: number // shu manbaning 30 kundagi oldingi qoidabuzarliklari
  hisobot: Hisobot
  demo?: boolean // demo manbadan (DEMO_KANAL / DEMO_INSTAGRAM): haqiqiy qoidabuzarlik emas
  tahlil_rejimi?: string // "Claude" | "Lokal: <model>" | "Qoidalar" | "Qoidalar (zaxira)"
  tasnif?: Tasnif | null // kuzatuv posti tasnifi (eski bildirishnomalarda yo'q)
  kanal?: string // manba username (inspektor tur tuzatishi uchun)
  post_id?: string
}

export interface BildirishnomaQator extends Omit<Bildirishnoma, 'hisobot'> {
  daraja: Daraja
  sarlavha: string
  moddalar: number[]
  topilmalar: number
  taxminlar?: number // tekshirilmagan LLM taxminlari (xavfga ta'sir qilmaydi)
  hisobot_id: string
  parchalar: string[] // reklamadagi qoidabuzar so'zlar (kartada ko'rinadi)
  matn_boshi: string // rasm bo'lmasa kartada matn ko'rsatiladi
}

export interface BFiltr {
  holat?: BHolat | 'faol' // faol = yangi + korilmoqda
  platforma?: Platforma
  daraja?: Daraja
  q?: string // manba, sarlavha yoki matn bo'yicha qidiruv
  tur?: 'reklama' | 'noaniq' // post tasnifi (oddiy postlar alohida ro'yxatda)
}

export type Saralash = 'yangi' | 'ogir' | 'auditoriya'

export const PLATFORMA: Record<Platforma, string> = {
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

export const B_HOLAT: Record<BHolat, string> = {
  yangi: 'Yangi',
  korilmoqda: "Ko'rib chiqilmoqda",
  tasdiqlangan: 'Qoidabuzarlik tasdiqlandi',
  rad_etilgan: 'Asossiz deb topildi',
}

export const B_HOLAT_KLASS: Record<BHolat, string> = {
  yangi: 'bg-brand-bg text-brand',
  korilmoqda: 'bg-sky-50 text-sky-800',
  tasdiqlangan: 'bg-slate-900 text-white',
  rad_etilgan: 'bg-slate-100 text-slate-500 line-through',
}

/** Topilmalar muhimlik tartibida: eng og'iri; tengida aniqrog'i (kam moddaga tayanadigani:
 *  "Energetik ichimlik", umumiy "aksiya taqiqi" emas). */
export function tartibla(h: Hisobot) {
  return [...h.topilmalar].sort(
    (a, b) => DARAJA_TARTIB[b.daraja] - DARAJA_TARTIB[a.daraja] || a.moddalar.length - b.moddalar.length,
  )
}

/** Bildirishnoma sarlavhasi: eng muhim topilma nomi. */
export function sarlavha(h: Hisobot): string {
  return tartibla(h)[0]?.nomi ?? 'Qoidabuzarlik ehtimoli'
}

export function qatorga(b: Bildirishnoma): BildirishnomaQator {
  const { hisobot: h, ...qolgan } = b
  return {
    ...qolgan,
    daraja: h.daraja,
    sarlavha: sarlavha(h),
    moddalar: [...new Set(h.topilmalar.flatMap((t) => t.moddalar))].sort((a, b) => a - b),
    topilmalar: h.topilmalar.length,
    hisobot_id: h.id,
    parchalar: [...new Set(tartibla(h).flatMap((t) => t.parchalar.map((p) => p.matn)))].slice(0, 4),
    matn_boshi: h.matn.slice(0, 240),
  }
}

// ------------------------------------------------------------------ namuna (server yo'q bo'lsa)

interface NamunaFayl {
  manbalar: (Omit<KuzatuvManbasi, 'oxirgi_tekshiruv'> & { oxirgi_daqiqa: number })[]
  bildirishnomalar: {
    id: string
    daqiqa_oldin: number
    holat: BHolat
    izoh: string | null
    manba: string
    material: Material
    takroriy: number
    hisobot: Hisobot
  }[]
}

type Holatlar = Record<string, { holat: BHolat; oqilgan: boolean; izoh: string | null }>
const KALIT = 'ai17_kuzatuv'
// Vaqtlar sahifa ochilgan paytga nisbatan: demo'da "12 daqiqa oldin" doim yangi ko'rinadi.
const HOZIR = Date.now()
const oldin = (daqiqa: number) => new Date(HOZIR - daqiqa * 60_000).toISOString()

// Namunaviy kreativlar (to'qima brendlar): src/mock/kuzatuv/<id>.svg
const RASMLAR = import.meta.glob<string>('../mock/kuzatuv/*.svg', { eager: true, query: '?url', import: 'default' })
const namunaRasm = (id: string) => RASMLAR[`../mock/kuzatuv/${id}.svg`] ?? null

/** story/reels tik, post kvadrat, efir/video yotiq (16:9), sayt banneri keng. */
export type RasmShakli = 'tik' | 'kvadrat' | 'yotiq' | 'keng'

/** Material turidan rasm shakli (server bermasa). */
export function rasmShakli(m: Material): RasmShakli {
  if (m.rasm_shakli) return m.rasm_shakli
  if (m.tur === 'story' || m.tur === 'reels') return 'tik'
  if (m.tur === 'banner') return 'keng'
  return m.tur === 'post' ? 'kvadrat' : 'yotiq'
}

let namunaKesh: Promise<NamunaFayl> | null = null
const namunaYukla = () => (namunaKesh ??= import('../mock/kuzatuv.json').then((m) => m.default as unknown as NamunaFayl))

function holatlarOl(): Holatlar {
  try {
    return JSON.parse(localStorage.getItem(KALIT) ?? '{}') as Holatlar
  } catch {
    return {}
  }
}

function holatlarYoz(h: Holatlar) {
  try {
    localStorage.setItem(KALIT, JSON.stringify(h))
  } catch {
    /* saqlanmasa ham sahifa ishlaydi */
  }
}

async function namunaManbalar(): Promise<KuzatuvManbasi[]> {
  const f = await namunaYukla()
  return f.manbalar.map(({ oxirgi_daqiqa, ...m }) => ({ ...m, oxirgi_tekshiruv: oldin(oxirgi_daqiqa) }))
}

async function namunaBildirishnomalar(): Promise<Bildirishnoma[]> {
  const f = await namunaYukla()
  const manbalar = await namunaManbalar()
  const holatlar = holatlarOl()
  // daqiqa_oldin < 0: sahifa ochilgandan keyin "keladi" (demo'da kuzatuv jonli ishlayotgani ko'rinadi).
  const hozir = Date.now()
  return f.bildirishnomalar.filter((b) => HOZIR - b.daqiqa_oldin * 60_000 <= hozir).map((b) => {
    const s = holatlar[b.id]
    const yaratilgan = oldin(b.daqiqa_oldin)
    return {
      id: b.id,
      yaratilgan,
      holat: s?.holat ?? b.holat,
      oqilgan: s?.oqilgan ?? b.holat !== 'yangi',
      izoh: s?.izoh !== undefined ? s.izoh : b.izoh,
      manba: manbalar.find((m) => m.id === b.manba)!,
      material: { ...b.material, rasm: namunaRasm(b.id) },
      takroriy: b.takroriy,
      hisobot: { ...structuredClone(b.hisobot), yaratilgan, dalil: { ...b.hisobot.dalil, olingan_vaqt: yaratilgan } },
    }
  })
}

/** Natija sahifasi namunadagi hisobotni ochishi uchun (`namuna-kz-001`). */
export async function kuzatuvHisoboti(id: string): Promise<Hisobot | null> {
  const b = (await namunaBildirishnomalar()).find((x) => x.hisobot.id === id)
  return b ? b.hisobot : null
}

// ------------------------------------------------------------------ server, zaxira bilan

/** Endpoint yo'q yoki server ishlamayapti: namunaga o'tamiz. Boshqa xato (500) ko'rsatiladi. */
async function serverdan<T>(url: string, init?: RequestInit): Promise<T | null> {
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

const YANGILANDI = 'kuzatuv:yangilandi'
const xabarBer = () => window.dispatchEvent(new Event(YANGILANDI))

export function filtrla(qatorlar: BildirishnomaQator[], f: BFiltr) {
  return qatorlar.filter(
    (b) =>
      (!f.holat || (f.holat === 'faol' ? b.holat === 'yangi' || b.holat === 'korilmoqda' : b.holat === f.holat)) &&
      (!f.platforma || b.manba.platforma === f.platforma) &&
      (!f.daraja || b.daraja === f.daraja) &&
      (!f.tur || amaldagiTur(b.tasnif) === f.tur) &&
      (!f.q || norm([b.manba.nomi, b.manba.handle, b.sarlavha, b.matn_boshi, ...b.parchalar].join(' ')).includes(norm(f.q.trim()))),
  )
}

export function saralash(qatorlar: BildirishnomaQator[], s: Saralash) {
  const q = [...qatorlar]
  if (s === 'ogir') q.sort((a, b) => DARAJA_TARTIB[b.daraja] - DARAJA_TARTIB[a.daraja] || b.topilmalar - a.topilmalar)
  if (s === 'auditoriya') q.sort((a, b) => (b.material.korishlar ?? b.manba.auditoriya ?? 0) - (a.material.korishlar ?? a.manba.auditoriya ?? 0))
  return q // 'yangi': serverdan kelgan tartib
}

export interface BRoyxat {
  bildirishnomalar: BildirishnomaQator[]
  namuna: boolean
}

/** Hamma bildirishnomalar (yangisi birinchi). Filtrlash sahifada: sonlar tablarda ham kerak. */
export async function bildirishnomalarOl(): Promise<BRoyxat> {
  const s = await serverdan<{ bildirishnomalar: BildirishnomaQator[] }>('/api/monitoring/alerts?limit=200')
  const qatorlar = s ? s.bildirishnomalar : (await namunaBildirishnomalar()).map(qatorga)
  qatorlar.sort((a, b) => b.yaratilgan.localeCompare(a.yaratilgan))
  return { bildirishnomalar: qatorlar, namuna: !s }
}

export async function bildirishnomaOl(id: string): Promise<{ data: Bildirishnoma | null; namuna: boolean }> {
  const s = await serverdan<Bildirishnoma>(`/api/monitoring/alerts/${encodeURIComponent(id)}`)
  if (s) return { data: s, namuna: false }
  return { data: (await namunaBildirishnomalar()).find((b) => b.id === id) ?? null, namuna: true }
}

export async function manbalarOl(): Promise<{ data: KuzatuvManbasi[]; namuna: boolean }> {
  const s = await serverdan<KuzatuvManbasi[]>('/api/monitoring/sources')
  return s ? { data: s, namuna: false } : { data: await namunaManbalar(), namuna: true }
}

/** Holat yoki o'qilganlikni o'zgartirish. Namunada brauzerda saqlanadi. */
export async function bildirishnomaYangila(
  b: Bildirishnoma,
  o: Partial<Pick<Bildirishnoma, 'holat' | 'oqilgan' | 'izoh'>>,
  namuna: boolean,
): Promise<Bildirishnoma> {
  let natija: Bildirishnoma
  if (namuna) {
    natija = { ...b, ...o }
    const h = holatlarOl()
    h[b.id] = { holat: natija.holat, oqilgan: natija.oqilgan, izoh: natija.izoh }
    holatlarYoz(h)
  } else {
    const s = await serverdan<Bildirishnoma>(`/api/monitoring/alerts/${encodeURIComponent(b.id)}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(o),
    })
    if (!s) throw new Error("Server bilan aloqa yo'q")
    natija = s
  }
  xabarBer()
  return natija
}

export async function hammasiniOqilganQil(qatorlar: BildirishnomaQator[], namuna: boolean) {
  const oqilmagan = qatorlar.filter((q) => !q.oqilgan)
  if (namuna) {
    const h = holatlarOl()
    for (const q of oqilmagan) h[q.id] = { holat: q.holat, oqilgan: true, izoh: q.izoh }
    holatlarYoz(h)
  } else {
    await Promise.all(
      oqilmagan.map((q) =>
        serverdan(`/api/monitoring/alerts/${encodeURIComponent(q.id)}`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ oqilgan: true }),
        }),
      ),
    )
  }
  xabarBer()
}

/** GET /api/monitoring/status: kuzatuvchi ishlayaptimi, oxirgi va keyingi tekshiruv, oxirgi tekshiruv natijasi. */
export interface KuzatuvHolati {
  ishlayapti: boolean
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
}

/** Serverdan holat; server yo'q bo'lsa null (namuna raqami ko'rsatilmaydi). */
export const kuzatuvHolatiOl = () => serverdan<KuzatuvHolati>('/api/monitoring/status')

/** "Manbalarni tekshirish" tugmasi: har manbadan eng so'nggi `har` ta post, fonda. Bir post faqat bir marta
 *  tekshiriladi (server seen.json). Tekshiruv allaqachon ketayotgan bo'lsa xato (409) matni qaytadi. */
export const tekshiruvniBoshla = (har = 1) => tekshiruvSorovi(`/api/monitoring/poll?limit=${har}&fon=true`)

/** Ketayotgan tekshiruvni to'xtatish: hozir tahlil qilinayotgan post tugaydi, qolganlari keyingi tekshiruvda. */
export const tekshiruvniToxtat = () => tekshiruvSorovi('/api/monitoring/poll/stop')

async function tekshiruvSorovi(url: string): Promise<void> {
  const res = await fetch(url, { method: 'POST' })
  if (res.ok) {
    xabarBer()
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
export function yangilanishniKuzat(fn: () => void) {
  window.addEventListener(YANGILANDI, fn)
  return () => window.removeEventListener(YANGILANDI, fn)
}

// ------------------------------------------------------------------ manbalarni boshqarish (admin)
// Serverda ADMIN_TOKEN bo'lsa, o'zgartirish shu kalit bilan (brauzerda saqlanadi); bo'lmasa kalitsiz. O'qish ochiq.

const ADMIN_KALIT = 'ai17_admin_kalit'
const ADMIN_ISM = 'ai17_admin_ism'

export function adminOl(): { kalit: string; ism: string } {
  try {
    return { kalit: localStorage.getItem(ADMIN_KALIT) ?? '', ism: localStorage.getItem(ADMIN_ISM) ?? '' }
  } catch {
    return { kalit: '', ism: '' }
  }
}

export function adminSaqla(kalit: string, ism: string) {
  try {
    localStorage.setItem(ADMIN_KALIT, kalit)
    localStorage.setItem(ADMIN_ISM, ism)
  } catch {
    /* saqlanmasa ham shu sessiyada ishlaydi */
  }
}

export interface ManbaJavob {
  manba: KuzatuvManbasi
  ogohlantirish?: string | null
}

async function adminSorov(url: string, method: string, body?: unknown): Promise<ManbaJavob> {
  const { kalit, ism } = adminOl()
  const res = await fetch(url, {
    method,
    headers: {
      'Content-Type': 'application/json',
      ...(kalit ? { Authorization: `Bearer ${kalit}` } : {}),
      ...(ism ? { 'X-Admin-Ism': encodeURIComponent(ism) } : {}),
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
  xabarBer()
  return data as ManbaJavob
}

export const manbaQosh = (b: {
  platforma: 'telegram' | 'instagram'
  username: string
  izoh?: string
  til?: ManbaTili
  turi?: ManbaTuri
}) =>
  adminSorov('/api/monitoring/sources', 'POST', { ...b, qoshgan: adminOl().ism || undefined })

export const manbaYangila = (
  id: string,
  o: { faol?: boolean; izoh?: string; nom?: string; til?: ManbaTili; turi?: ManbaTuri },
) =>
  adminSorov(`/api/monitoring/sources/${encodeURIComponent(id)}`, 'PATCH', { ...o, qoshgan: adminOl().ism || undefined })

export const manbaOchir = (id: string) => adminSorov(`/api/monitoring/sources/${encodeURIComponent(id)}`, 'DELETE')

// ------------------------------------------------------------------ post tasnifi: oddiy postlar va inspektor tuzatishi

/** "Oddiy postlar": tasnif bo'yicha reklama emas, tahlil qilinmagan (sababi bilan). Server yo'q bo'lsa bo'sh. */
export async function oddiyPostlarOl(): Promise<OddiyPost[]> {
  return (await serverdan<OddiyPost[]>('/api/monitoring/posts?turi=oddiy&limit=200')) ?? []
}

/** Inspektor: "Bu reklama" / "Bu oddiy post". Audit logga va baholash to'plamiga yoziladi. */
export async function postTuriniOzgartir(p: {
  platforma: Platforma
  kanal: string
  post_id: string
  turi: 'reklama' | 'oddiy'
}): Promise<{ oldingi: string | null; yangi: string; tahlil: boolean }> {
  const { ism } = adminOl()
  const res = await fetch('/api/monitoring/posts/turi', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...(ism ? { 'X-Admin-Ism': encodeURIComponent(ism) } : {}) },
    body: JSON.stringify(p),
  })
  const d = (await res.json().catch(() => null)) as { detail?: unknown } | null
  if (!res.ok) throw new Error(typeof d?.detail === 'string' ? d.detail : `Server xatosi (${res.status})`)
  xabarBer()
  return d as unknown as { oldingi: string | null; yangi: string; tahlil: boolean }
}
