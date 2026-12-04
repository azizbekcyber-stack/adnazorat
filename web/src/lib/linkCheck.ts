// Havola tekshiruvi: bitta maydon, havola turi avtomatik aniqlanadi; sahifa yoki kanal uchun oxirgi N ta post.
// Server: app/link_check.py (GET /api/links/estimate, POST /api/links/check, GET /api/links/checks[/{id}]).
import { json, request } from './api'
import type { Severity } from './types'
import type { BulkCounts, BulkSourceState } from './bulkCheck'

export type LinkKind = 'tg_post' | 'tg_kanal' | 'ig_akkaunt' | 'ig_post'

export const LINK_KIND: Record<LinkKind, string> = {
  tg_post: 'Telegram post',
  tg_kanal: 'Telegram kanal',
  ig_akkaunt: 'Instagram akkaunt',
  ig_post: 'Instagram post',
}

export const N_CHOICES = [5, 10, 20, 30] as const
export const N_DEFAULT = 10

export interface DetectedLink {
  kind: LinkKind
  platform: 'telegram' | 'instagram'
  name: string | null // kanal yoki akkaunt (Instagram post havolasida bo'lmasligi mumkin)
}

const IG_RESERVED = new Set(['p', 'reel', 'reels', 'tv', 'stories', 'explore', 'accounts', 'direct', 'about', 'developer'])
const TG_POST = /^(?:https?:\/\/)?(?:www\.)?(?:t\.me|telegram\.me)\/(?:s\/)?([A-Za-z0-9_]{4,64})\/(\d+)\/?(?:\?.*)?$/i
const TG_CHANNEL = /^(?:(?:https?:\/\/)?(?:www\.)?(?:t\.me|telegram\.me)\/(?:s\/)?|@)([A-Za-z0-9_]{4,64})\/?(?:\?.*)?$/i
const IG_POST = /^(?:https?:\/\/)?(?:www\.)?instagram\.com\/(?:([A-Za-z0-9._]{1,30})\/)?(?:reel|reels|p|tv)\/[A-Za-z0-9_-]{5,}\/?(?:\?.*)?$/i
const IG_ACCOUNT = /^(?:https?:\/\/)?(?:www\.)?instagram\.com\/([A-Za-z0-9._]{1,30})\/?(?:\?.*)?$/i

/** Serverdagi app/link_check.detect bilan bir xil qoidalar (forma uchun; yakuniy tekshiruv serverda). */
export function detectLink(raw: string): DetectedLink | null {
  const s = raw.trim()
  let m = TG_POST.exec(s)
  if (m) return { kind: 'tg_post', platform: 'telegram', name: m[1] }
  m = IG_POST.exec(s)
  if (m) {
    const user = m[1] && !IG_RESERVED.has(m[1].toLowerCase()) ? m[1].toLowerCase() : null
    return { kind: 'ig_post', platform: 'instagram', name: user }
  }
  m = IG_ACCOUNT.exec(s)
  if (m && !IG_RESERVED.has(m[1].toLowerCase())) return { kind: 'ig_akkaunt', platform: 'instagram', name: m[1].toLowerCase() }
  m = TG_CHANNEL.exec(s)
  if (m) return { kind: 'tg_kanal', platform: 'telegram', name: m[1] }
  return null
}

export interface LinkEstimate {
  n: number
  vaqt_s: number
  narx_usd: number
  asos: string
}

export const estimateLinkCheck = (platform: 'telegram' | 'instagram', n: number) =>
  request<LinkEstimate>(`/api/links/estimate?platforma=${platform}&n=${n}`)

export interface LinkCheckRow {
  post_id: string
  havola: string | null
  sana: string | null
  holat: 'navbatda' | 'ishlamoqda' | 'tayyor' | 'xato' | 'natijasiz' // natijasiz: avval ko'rilgan, natija saqlanmagan
  tur?: 'reklama' | 'noaniq' | 'oddiy' | 'yashirin_reklama_ehtimoli'
  // nima tahlil qilindi: to'liq video (kadr + nutq) / faqat matn va muqova (Instagram videoni bermadi) / rasm / matn
  tahlil_turi?: 'video' | 'matn_muqova' | 'rasm' | 'matn' | 'tasnif' | null
  sabab?: string | null
  reklama_shakli?: string | null
  hisobot?: string | null
  daraja?: Severity | null
  sarlavha?: string | null
  matn_boshi?: string
  material_turi?: string
  keshdan?: boolean
  xato?: string
  llm_asl?: { turi: string; sabab?: string | null } | null // qoida o'zgartirgan tasnifda modelning asl javobi
  bildirishnoma?: string | null // ommaviy tekshiruv: shu postning bildirishnomasi
  /** Avval tahlil qilingan (kuzatuv, havola yoki ommaviy tekshiruvda): saqlangan natija ko'rsatiladi. */
  avval?: { sana: string | null; tekshiruv: string | null; tekshiruv_turi: 'havola' | 'ommaviy' | 'kuzatuv' | null } | null
}

export interface LinkCheckCounts {
  tekshirildi: number
  reklama: number
  noaniq: number
  oddiy: number
  QIZIL: number
  SARIQ: number
  xato: number
  keshdan: number
}

/** Ketayotgan vazifa yoki tayyor "Tekshiruv" yozuvi (bir xil id). */
export interface LinkCheck {
  id: string
  tur: 'havola' | 'tekshiruv' | 'ommaviy' | 'ommaviy_tekshiruv' // ommaviy: kuzatuvdagi manbalar
  holat: 'kutilmoqda' | 'ishlamoqda' | 'tayyor' | 'xato'
  bosqich?: string
  havola: string
  n: number
  xato?: string | null
  jarayon?: { jami: number; tayyor: number }
  postlar?: LinkCheckRow[]
  // tayyor yozuvda:
  manba_turi?: string // tekshiruvda ishlatilgan akkaunt turi (bloger / brend)
  platforma?: 'telegram' | 'instagram'
  manba?: string
  havola_turi?: LinkKind
  boshlangan?: string
  tugagan?: string
  vaqt_s?: number
  sanoqlar?: LinkCheckCounts
  // ommaviy tekshiruvda:
  manbalar?: BulkSourceState[]
  rejim?: { rejim: string; n?: number | null; dan?: string | null; gacha?: string | null }
  kim?: string
  toxtatilmoqda?: boolean
  toxtatildi?: boolean
  log?: string[]
  bulkCounts?: BulkCounts
  qayta_tiklandi?: string // eski ommaviy tekshiruv: postlar ro'yxati saqlangan natijalardan tiklangan
}

export type AccountKind = 'bloger' | 'brend'

/** Server: havola turi va manba kuzatuv registrida bo'lsa uning turi (formadagi "Akkaunt turi" shundan to'ladi). */
export const detectOnServer = (havola: string) =>
  request<{ tur: LinkKind; registr_turi: string | null }>(`/api/links/detect?havola=${encodeURIComponent(havola)}`)

export const startLinkCheck = (havola: string, n: number, akkaunt?: string, turi?: AccountKind) =>
  request<LinkCheck>('/api/links/check', json({ havola, n, akkaunt: akkaunt || undefined, turi }))

export const getLinkCheck = (id: string) => request<LinkCheck>(`/api/links/checks/${encodeURIComponent(id)}`)

export type LinkCheckSummary = Pick<
  LinkCheck,
  'id' | 'tur' | 'havola' | 'platforma' | 'manba' | 'havola_turi' | 'n' | 'tugagan' | 'vaqt_s' | 'sanoqlar' | 'rejim'
> & { manbalar_soni?: number; manbalar_nomi?: string[] }

export async function listLinkChecks(): Promise<LinkCheckSummary[]> {
  try {
    return await request<LinkCheckSummary[]>('/api/links/checks?limit=50')
  } catch {
    return [] // server yo'q: tarixda bo'lim ko'rinmaydi
  }
}

export const linkCheckPdf = (id: string) => `/api/links/checks/${encodeURIComponent(id)}/pdf`
