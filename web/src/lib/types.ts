// Server javobining turlari: docs/14, 5-bo'lim (models/namuna_natija.json dagi haqiqiy javoblardan).

export type Daraja = 'QIZIL' | 'SARIQ' | 'YASHIL'
export type Nuqta = [number, number] // [x, y], asl rasm pikselida
export type Ramka = [Nuqta, Nuqta, Nuqta, Nuqta] // chap-yuqoridan soat yo'nalishida

/** `matn` dagi belgi o'rni (Python indeksi: emoji 1 belgi). */
export interface Parcha {
  start: number
  end: number
  matn: string
}

export interface Iqtibos {
  modda: number
  modda_nomi: string
  paragraflar: number[]
  iqtibos: string
}

export interface Sanksiya {
  kodlar: string[]
  bhm: [number, number]
  som: [number, number]
  iqtiboslar: Iqtibos[]
  izoh: string | null
}

export interface OxshashQaror {
  id: string
  holat: string
  moddalar: number[]
  natija: string
  manba: string
  sana: string
  manba_turi: string
}

export interface Topilma {
  id: string
  qoida_id: string
  nomi: string
  moddalar: number[]
  daraja: Daraja
  iqtiboslar: Iqtibos[]
  tur: 'match' | 'missing'
  parchalar: Parcha[]
  yetishmaydi: string[]
  dalil: Parcha[]
  izoh: string
  tavsiya: string
  savol: string
  sanksiya: Sanksiya | null
  oxshash_qarorlar: OxshashQaror[]
  rasmdagi_joylar?: Ramka[]
  kadrlar?: { indeks: number; vaqt_s: number; joylar: Ramka[] }[] // faqat videoda
  signal: string
  moslik: string[]
  ishonch: number
}

export interface Eslatma {
  id: string
  nomi: string
  matn: string
  iqtiboslar: Iqtibos[]
  parchalar: Parcha[]
}

export interface OcrSatr {
  matn: string
  box: Ramka
  ishonch: number
  model: string
  balandlik: number
  muqobil: Record<string, { matn: string; ishonch: number }>
}

export interface Ocr {
  matn: string
  satrlar: OcrSatr[]
  olcham: [number, number]
  mayda_satrlar: number[]
  oqilmagan_bloklar: number
  vaqt_ms: number
  claude_oqidi?: boolean // "+ Claude" rejimida qiyin fotoni Claude o'qigan
  ocr_matni?: string // shunda OCR'ning o'zi o'qigan matn
}

export type Qaror = 'tasdiqlash' | 'rad_etish'

export interface KoribChiqish {
  topilma: string
  qaror: Qaror
  izoh: string | null
  vaqt: string
}

export interface Hisobot {
  id: string
  kirish_turi: 'matn' | 'rasm' | 'havola' | 'video'
  yaratilgan: string
  dalil: {
    sha256: string
    havola: string | null
    olingan_vaqt: string
    fayl?: string
    post_sanasi?: string
    korishlar?: string | number
  }
  ogohlantirish: string
  rejim: { llm: string; llm_xato: string | null; model: string | null; foto_oqish?: string | null; chetga_chiqdi?: boolean }
  matn_manbasi?: string
  korib_chiqish: KoribChiqish[]

  matn: string
  til: string
  kategoriya: string
  kategoriyalar: string[]
  kategoriya_ballari: Record<string, number>
  daraja: Daraja
  reklama_ehtimoli: 'reklama' | 'noaniq' | 'reklama_emas'
  reklama_ehtimoli_sabab: string[]
  topilmalar: Topilma[]
  sanksiya: Sanksiya | null
  eslatmalar: Eslatma[]
  aralash_alifbo_sozlar: string[]
  kanal: string | null
  kanal_turi: string | null
  sana: string
  sana_manbasi: string
  vaqt_ms: number
  ocr?: Ocr
  llm?: Record<string, unknown>
  video?: VideoMalumot
}

/** Video tahlili (POST /api/analyze/video). Kadr rasmi: /api/reports/{id}/kadr/{indeks}?belgilangan=1 */
export interface VideoMalumot {
  davomiylik_s: number
  fps: number
  olcham: [number, number]
  jami_kadrlar: number
  olingan_kadrlar: number
  kadrlar: { indeks: number; vaqt_s: number; sahna_almashdi: boolean; satrlar: number }[]
  satrlar: { matn: string; birinchi_vaqt_s: number; kadrlar: number[] }[]
  ocr_vaqt_ms: number
  nutq: null
}

export interface Health {
  holat: string
  versiya: string
  qoidalar: number
  rejim: { llm: string; llm_xato: string | null; model: string | null }
  ocr: string
  pdf: boolean
}

export type QarorHolati = 'korilmagan' | 'tasdiqlangan' | 'rad_etilgan'

/** Tahlillar tarixidagi bitta qator (GET /api/reports). */
export interface TarixQator {
  id: string
  yaratilgan: string
  kirish_turi: string
  daraja: Daraja
  kategoriya: string
  matn: string
  topilmalar: number
  holat: QarorHolati
  kanal: string | null
}

export interface KanalSkaner {
  id: string
  kanal: string
  limit: number
  manba: string
  holat: 'kutilmoqda' | 'ishlamoqda' | 'tayyor' | 'xato'
  boshlangan: string
  tugagan: string | null
  xato: string | null
  natija: {
    manba: 'internet' | 'kesh'
    kanal_turi: string | null
    kanal_nomi: string | null
    postlar: number
    reklama_postlar: number
    daraja: Partial<Record<Daraja, number>>
    qoidabuzarlik_ulushi: number
    xavf_balli: number
    qoidalar: Record<string, number>
    takroriy_shoshirish: { ibora: string; kunlar_soni: number; kunlar: string[]; postlar: string[]; izoh: string }[]
    eng_ogir: { havola: string | null; sana: string; daraja: Daraja; qoidalar: string[]; matn: string }[]
    postlar_royxati: {
      havola: string | null
      sana: string
      daraja: Daraja
      qoidalar: string[]
      reklama_ehtimoli: string
      matn: string
    }[]
  } | null
}

export interface BenchmarkRejim {
  rejim: 'none' | 'local' | 'claude' | 'claude_only'
  nomi: string
  model: string | null
  holat: 'tayyor' | 'kutilmoqda'
  qizil_f1: number | null
  modda_f1: number | null
  daraja_aniqligi: number | null
  asossiz_ayblov?: { soni: number; jami: number; ulushi: number; qizil_hukmlar: number; qizil_ichida_ulushi: number } | null
  claude_oqish?: boolean
  toqima_modda: number | null
  vaqt_ms: number | null
  narx_1000_usd: number | null
  chetga_chiqadi: boolean
  toplamlar: Record<string, unknown> | null
}

export interface Benchmark {
  toplam: string
  yangilangan: string
  rejimlar: BenchmarkRejim[]
}
