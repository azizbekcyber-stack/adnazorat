// Qoidalar va nomlar ro'yxati (knowledge/*.yaml nusxasi, soxta ma'lumot emas): server /api/meta javob bermaganda
// tahlil formasidagi ro'yxatlar bo'sh qolmasin.
import metaJson from '../mock/meta.json'

export interface Meta {
  qoidalar: { id: string; nomi: string; moddalar: number[]; daraja: string | null }[]
  kategoriyalar: { id: string; nomi: string }[]
  kanal_turlari: Record<string, string>
  manba_turlari: string[]
  darajalar: string[]
  ogohlantirish: string
}

export const sampleMeta = metaJson as Meta
