// Manba profili: GET /api/monitoring/sources/{id}/profil (app/profile.py).
import { request } from './api'
import type { AlertRow, MonitoringSource, Platform } from './monitoring'
import type { Severity } from './types'

export type PostState = 'qizil' | 'sariq' | 'ehtimol' | 'oddiy' | 'tekshirilmagan'

export interface ProfilePost {
  post_id: string
  sana: string | null
  havola: string | null
  material_turi?: string | null
  video?: boolean
  muqova?: string | null
  korishlar?: number | null
  layklar?: number | null
  holat: PostState
  daraja: Severity | null
  tur: string | null
  hisobot: string | null
  bildirishnoma: string | null
  tasdiqlangan: boolean
  ochiq: boolean
  ochish: string | null
}

export interface SourceProfile {
  manba: MonitoringSource
  profil: {
    nomi: string
    username: string
    platforma: Platform
    turi: string
    obunachilar: number | null
    kuzatadi: number | null
    postlar: number | null
    bio: string | null
    website: string | null
    avatar: string | null
    havola: string | null
    tasdiqlangan_akkaunt: boolean | null
  }
  korsatkichlar: {
    tekshirilgan_postlar: number
    ochiq_qizil: number
    ochiq_sariq: number
    ehtimol: number
    tasdiqlangan: number
    oxirgi_tekshiruv: string | null
  }
  postlar: ProfilePost[]
  ochiq_ishlar: AlertRow[]
  brendlar: {
    brend: string
    beruvchi?: string // TARMOQ=1: reklama beruvchi sahifasi (/beruvchi/:id)
    postlar: number
    oxirgi: string | null
    belgi: { bor: number; yoq: number; nomalum: number }
  }[]
  tarix: { vaqt: string; kim: string; amal: string; manba: string; oldin: unknown; keyin: unknown }[]
  yangilangan: string | null
  xato: string | null
}

export const getProfile = (id: string, refresh = false) =>
  request<SourceProfile>(`/api/monitoring/sources/${encodeURIComponent(id)}/profil${refresh ? '?yangilash=true' : ''}`)

export const profileUrl = (id: string) => `/manba/${encodeURIComponent(id)}`
