// Reklama beruvchilar tarmog'i (TARMOQ=1) va kreativlar (KREATIV=1). Imkoniyatlar serverdagi .env bayroqlari bilan
// yoqiladi: /api/health -> imkoniyatlar. O'chiq bo'lsa menyuda yo'q, API 404 qaytaradi.
import { useEffect, useState } from 'react'
import { request } from './api'
import { getAdmin } from './monitoring'

export interface Features {
  kreativ: boolean
  tarmoq: boolean
}

let cached: Promise<Features> | null = null

function loadFeatures(): Promise<Features> {
  cached ??= request<{ imkoniyatlar?: Partial<Features> }>('/api/health').then(
    (h) => ({ kreativ: !!h.imkoniyatlar?.kreativ, tarmoq: !!h.imkoniyatlar?.tarmoq }),
    () => ({ kreativ: false, tarmoq: false }),
  )
  return cached
}

export function useFeatures(): Features {
  const [f, setF] = useState<Features>({ kreativ: false, tarmoq: false })
  useEffect(() => {
    let alive = true
    loadFeatures().then((v) => alive && setF(v))
    return () => {
      alive = false
    }
  }, [])
  return f
}

export type EdgeState = 'qizil' | 'sariq' | 'binafsha' | 'kulrang'

export interface Advertiser {
  id: string
  nomi: string
  aliaslar: { nom: string; soni: number }[]
  blogerlar: number
  manbalar: number
  postlar: number
  belgisiz_foiz: number | null
  ochiq_qizil: number
  ochiq_sariq: number
  binafsha: number
  tasdiqlangan: number
  qamrov: number
  oxirgi: string | null
}

export interface NetworkEdge {
  beruvchi: string
  manba: string // "instagram/username"
  postlar: number
  belgisiz: number
  ochiq_qizil: number
  ochiq_sariq: number
  binafsha: number
  tasdiqlangan: number
  qamrov: number
  oxirgi: string | null
  munosabat: "o'z akkaunti" | 'homiylik' | 'noaniq'
  holat: EdgeState
  havolalar: string[]
}

export interface NetworkSource {
  id: string
  platforma: string
  kanal: string
  turi: string | null
  nomi?: string
  obunachilar?: number | null
  postlar?: number
  qamrov?: number // bog'langan postlari, har biri bir marta
  holat?: EdgeState
}

export interface Network {
  beruvchilar: Advertiser[]
  manbalar: NetworkSource[]
  boglanishlar: NetworkEdge[]
  // tarmoq bo'yicha jami: har post bir marta (bir nechta reklama beruvchiga bog'langan bo'lsa ham)
  jami: {
    beruvchilar: number
    manbalar: number
    postlar: number
    belgisiz: number
    ochiq_qizil: number
    ochiq_sariq: number
    binafsha: number
    tasdiqlangan: number
    qamrov: number
  }
  rad_etilganlar: { id: string; kalitlar: string[]; kim: string | null; vaqt: string | null }[]
}

export interface NetworkPost {
  platforma: string
  kanal: string
  havola: string
  sana: string | null
  qamrov: number | null
  belgi_bor: boolean | null
  reklama_shakli: string | null
  turi: string | null
  bildirishnoma: string | null
  holat: string | null
  daraja: string | null
  hisobot: string | null
  nomlar: [string, string][]
}

export interface CreativeSummary {
  id: string
  soni: number
  manbalar: number
  birinchi: string | null
  oxirgi: string | null
  jami_qamrov: number
}

export type CardState = 'qizil' | 'sariq' | 'ehtimol' | 'tasdiqlangan' | 'oddiy' | 'tekshirilmagan'

/** Reklama beruvchi sahifasidagi post kartasi. */
export interface AdvertiserPost {
  platforma: string
  kanal: string
  havola: string | null
  sana: string | null
  qamrov: number | null
  belgi_bor: boolean | null
  bildirishnoma: string | null
  hisobot: string | null
  turi: string | null
  post_id: string | null
  muqova: string | null
  video: boolean
  holat: CardState
  daraja: string | null
  topilma: { nomi: string; daraja: string; moddalar: number[]; qoida_id: string } | null
  sabab: string | null // ish ochilmagan bo'lsa: nega
  ish_ochish: boolean // inspektor qo'lda ish ocha oladi
  ochish: string | null
}

export interface AdvertiserEdge extends NetworkEdge {
  manba_id: string
  platforma: string
  username: string
  nomi: string
  obunachilar: number | null
  avatar: string | null
  belgisiz_foiz: number | null
}

export interface CreativeCard extends CreativeSummary {
  muqova: string
  davomiylik_s: number | null
  blogerlar: string[]
}

export interface AdvertiserProfile extends Advertiser {
  kategoriya: { id: string; nomi: string } | null
  xulosa: string
  xavf: 'qizil' | 'sariq' | 'binafsha' | null
  boglanishlar: AdvertiserEdge[]
  postlar_royxati: AdvertiserPost[]
  kreativlar: CreativeCard[] // faqat >= 2 joylashuvli
  kreativlar_jami: number
  haftalar: { hafta: string; boshlanish: string; postlar: number; ochiq: number }[]
  birinchi: string | null
  oxirgi: string | null
  oz_akkaunt: { platforma: string; username: string; kuzatuvda: boolean; manba_id: string } | null
}

export interface Placement {
  hisobot: string
  platforma: string | null
  kanal: string | null
  post_id: string | null
  havola: string | null
  sana: string | null
  qamrov: number | null
  belgi_bor: boolean | null
  reklama_beruvchi: string | null
  turi: string | null
  bildirishnoma: string | null
  daraja: string | null
  holat: string | null
  qayta_ishlatilgan: boolean
  moslik?: { bilan: string; ball: number; sabab: string }
}

export interface Creative extends CreativeSummary {
  reklama_beruvchi: string | null
  joylashuvlar: Placement[]
}

export const getNetwork = () => request<Network>('/api/tarmoq')
export const getAdvertiser = (id: string) => request<AdvertiserProfile>(`/api/tarmoq/beruvchi/${encodeURIComponent(id)}`)
export const getCreatives = () => request<{ jami: number; takrorlangan: number; kreativlar: Creative[] }>('/api/kreativlar')
export const getCreative = (id: string) => request<Creative>(`/api/kreativlar/${encodeURIComponent(id)}`)

async function adminPost<T>(url: string, body: unknown): Promise<T> {
  const { key, name } = getAdmin()
  const res = await fetch(url, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(key ? { Authorization: `Bearer ${key}` } : {}),
      ...(name ? { 'X-Admin-Ism': encodeURIComponent(name) } : {}),
    },
    body: JSON.stringify(body),
  })
  const d = (await res.json().catch(() => null)) as (T & { detail?: unknown }) | null
  if (!res.ok || !d) throw new Error(typeof d?.detail === 'string' ? d.detail : `Server xatosi (${res.status})`)
  return d
}

/** Ikki reklama beruvchi bitta (audit logga yoziladi). */
export const mergeAdvertisers = (manba: string, ichiga: string) => adminPost('/api/tarmoq/birlashtirish', { manba, ichiga })

/** "Bu reklama beruvchi emas" (emas=true) yoki qayta tiklash (emas=false). Audit logga yoziladi. */
export const rejectAdvertiser = (beruvchi: string, emas = true) => adminPost('/api/tarmoq/emas', { beruvchi, emas })

/** Inspektor ishni qo'lda ochadi (audit logga yoziladi). */
export const openCase = (hisobot: string, sabab?: string) =>
  adminPost<{ id: string; toifa: string | null; holat: string }>('/api/tarmoq/ish-ochish', { hisobot, sabab })

/** Aliaslarni alohida reklama beruvchiga ajratish (audit logga yoziladi). */
export const splitAdvertiser = (beruvchi: string, aliaslar: string[]) =>
  adminPost<{ id: string }>('/api/tarmoq/ajratish', { beruvchi, aliaslar })

export const EDGE_COLOR: Record<EdgeState, string> = {
  qizil: 'var(--color-qizil)',
  sariq: 'var(--color-sariq-chart)',
  binafsha: 'var(--color-purple-600)',
  kulrang: 'var(--color-slate-300)',
}

export const EDGE_LABEL: Record<EdgeState, string> = {
  qizil: 'ochiq QIZIL',
  sariq: 'ochiq SARIQ',
  binafsha: 'yashirin reklama ehtimoli',
  kulrang: "ochiq ish yo'q",
}

/** "instagram/username" -> manba profili sahifasining id si ("ig-username" / "tg-kanal"). */
export function sourcePageId(sid: string): string {
  const [pl, ...rest] = sid.split('/')
  const user = rest.join('/')
  return `${pl === 'instagram' ? 'ig' : pl === 'telegram' ? 'tg' : pl}-${user}`
}
