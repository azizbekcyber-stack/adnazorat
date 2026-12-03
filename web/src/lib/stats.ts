// Panel: "Tekshirilgan postlar" — serverdagi haqiqiy yozuvlardan (GET /api/statistika/postlar, app/stats.py).
import { request } from './api'

export type PostSource = 'kuzatuv' | 'ommaviy' | 'havola' | 'qolda'
export type PostKindCount = 'reklama' | 'yashirin_reklama_ehtimoli' | 'noaniq' | 'oddiy' | 'tasnifsiz'

export interface PeriodStats {
  jami: number
  manba: Record<PostSource, number>
  turi: Record<PostKindCount, number>
}

export interface PostStats {
  bugun: PeriodStats
  hafta: PeriodStats
  jami: PeriodStats
  vaqt: string
}

export const getPostStats = () => request<PostStats>('/api/statistika/postlar')

export const SOURCE_LABEL: Record<PostSource, string> = {
  kuzatuv: 'Kuzatuv',
  ommaviy: 'Ommaviy',
  havola: 'Havola',
  qolda: "Qo'lda",
}

export const KIND_LABEL: Record<PostKindCount, string> = {
  reklama: 'Reklama',
  yashirin_reklama_ehtimoli: 'Yashirin ehtimol',
  noaniq: 'Noaniq',
  oddiy: 'Oddiy',
  tasnifsiz: 'Tasnifsiz',
}
