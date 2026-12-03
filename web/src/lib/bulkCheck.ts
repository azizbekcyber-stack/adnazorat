// Kuzatuvdagi manbalarni ommaviy tekshirish (Manbalar sahifasi). Server: app/link_check.py (bulk qismi):
// POST /api/monitoring/bulk/estimate, POST /api/monitoring/bulk (ADMIN_TOKEN, audit), POST /api/links/checks/{id}/stop.
// Natija va jarayon Havola tekshiruvi bilan bir xil joyda: GET /api/links/checks/{id} (/tekshiruv/:id sahifasi).
import { json, request } from './api'
import { getAdmin } from './monitoring'

export type BulkMode = { rejim: 'n'; n: 5 | 10 | 100 } | { rejim: 'hammasi' } | { rejim: 'oraliq'; dan: string; gacha: string }

export interface BulkEstimateRow {
  id: string
  manba: string
  nomi: string
  platforma: 'telegram' | 'instagram'
  jami_media: number | null
  postlar: number | null
  taxmin: boolean
  avval_korilgan: number
  vaqt_s: number
  narx_usd: number
  izoh: string | null
}

export interface BulkEstimate {
  manbalar: BulkEstimateRow[]
  jami: { postlar: number; vaqt_s: number; narx_usd: number; avval_korilgan: number }
  tasdiq_kerak: boolean
  izohlar: string[]
}

export interface BulkCounts {
  tekshirildi: number
  reklama: number
  noaniq: number
  oddiy: number
  QIZIL: number
  SARIQ: number
  xato: number
  avval_korilgan: number
}

export interface BulkSourceState {
  id: string
  manba: string
  nomi: string
  platforma: 'telegram' | 'instagram'
  holat: 'navbatda' | 'postlar olinmoqda' | 'ishlamoqda' | 'tayyor' | 'xato' | 'toxtatildi'
  jami: number
  tayyor: number
  sanoqlar: BulkCounts
  bildirishnomalar: string[]
  izoh: string | null
  xato: string | null
}

const body = (ids: string[], m: BulkMode) => ({ manbalar: ids, ...m })

export const estimateBulk = (ids: string[], m: BulkMode) =>
  request<BulkEstimate>('/api/monitoring/bulk/estimate', json(body(ids, m)))

/** ADMIN_TOKEN bilan (serverda bo'lsa); audit logga kim, manbalar, postlar va narx yoziladi. */
export async function startBulk(ids: string[], m: BulkMode): Promise<{ id: string }> {
  const { key, name } = getAdmin()
  const res = await fetch('/api/monitoring/bulk', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(key ? { Authorization: `Bearer ${key}` } : {}),
      ...(name ? { 'X-Admin-Ism': encodeURIComponent(name) } : {}),
    },
    body: JSON.stringify(body(ids, m)),
  })
  const d = (await res.json().catch(() => null)) as { detail?: unknown; id?: string } | null
  if (!res.ok) throw new Error(typeof d?.detail === 'string' ? d.detail : `Server xatosi (${res.status})`)
  return d as { id: string }
}

export async function stopCheck(id: string): Promise<void> {
  await request(`/api/links/checks/${encodeURIComponent(id)}/stop`, { method: 'POST' })
}

export const modeLabel = (m?: { rejim: string; n?: number | null; dan?: string | null; gacha?: string | null }) =>
  !m ? '' : m.rejim === 'n' ? `oxirgi ${m.n} ta` : m.rejim === 'hammasi' ? 'hammasi' : `${m.dan} – ${m.gacha}`
