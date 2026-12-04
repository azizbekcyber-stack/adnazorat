// Server javobining turlari: docs/14, 5-bo'lim (models/namuna_natija.json dagi haqiqiy javoblardan).

export type Severity = 'QIZIL' | 'SARIQ' | 'YASHIL'
export type Point = [number, number] // [x, y], asl rasm pikselida
export type Box = [Point, Point, Point, Point] // chap-yuqoridan soat yo'nalishida

/** `matn` dagi belgi o'rni (Python indeksi: emoji 1 belgi). */
export interface Span {
  start: number
  end: number
  matn: string
}

export interface Quote {
  modda: number
  modda_nomi: string
  paragraflar: number[]
  iqtibos: string
}

export interface Sanction {
  kodlar: string[]
  bhm: [number, number]
  som: [number, number]
  iqtiboslar: Quote[]
  izoh: string | null
}

export interface SimilarDecision {
  id: string
  holat: string
  moddalar: number[]
  natija: string
  manba: string
  sana: string
  manba_turi: string
}

export interface Finding {
  id: string
  qoida_id: string
  nomi: string
  moddalar: number[]
  daraja: Severity
  iqtiboslar: Quote[]
  tur: 'match' | 'missing'
  parchalar: Span[]
  yetishmaydi: string[]
  dalil: Span[]
  izoh: string
  tavsiya: string
  savol: string
  sanksiya: Sanction | null
  oxshash_qarorlar: SimilarDecision[]
  rasmdagi_joylar?: Box[]
  kadrlar?: { indeks: number; vaqt_s: number; joylar: Box[] }[] // faqat videoda
  vaqt_s?: number | null // video: topilma videoning qaysi soniyasida
  oraliq_s?: [number, number] | null // video: topilma dalillarining vaqt oralig'i (birinchi iqtibosdan oxirgisigacha)
  oraliqlar_s?: [number, number][] | null // har iqtibosning o'z oralig'i (3 s dan yaqinlari birlashtirilgan)
  qism?: number | null // video: reklama qismi indeksi
  manba?: string[] // video: nutq | kadr | izoh
  signal: string
  moslik: string[]
  ishonch: number
}

export interface Note {
  id: string
  nomi: string
  matn: string
  iqtiboslar: Quote[]
  parchalar: Span[]
}

export interface OcrLine {
  matn: string
  box: Box
  ishonch: number
  model: string
  balandlik: number
  muqobil: Record<string, { matn: string; ishonch: number }>
}

export interface Ocr {
  matn: string
  satrlar: OcrLine[]
  olcham: [number, number]
  mayda_satrlar: number[]
  oqilmagan_bloklar: number
  vaqt_ms: number
  claude_oqidi?: boolean // "+ Claude" rejimida qiyin fotoni Claude o'qigan
  ocr_matni?: string // shunda OCR'ning o'zi o'qigan matn
}

export type Decision = 'tasdiqlash' | 'rad_etish'

export interface Review {
  topilma: string
  qaror: Decision
  izoh: string | null
  vaqt: string
}

/** Native integratsiya belgilari (server: app/native_ad.py). */
export interface NativeSignal {
  kod: 'a' | 'b' | 'c' | 'd' | 'e' | 'f'
  nomi: string
  bor: boolean
  dalil: { iqtibos: string; manba: 'kadr' | 'nutq' | 'izoh' | 'post' | 'vision'; vaqt_s: number | null }[]
  izoh: string
}

export interface NativeCheck {
  belgilar: NativeSignal[]
  soni: number
  chegara: number
  brend: string | null
  mahsulot: string | null
  xulosa: 'yashirin_reklama_ehtimoli' | null
  manba: 'llm' | 'qoidalar'
  nima_qilish: string | null
}

/** KREATIV=1: shu post ma'lum kreativga mos keldi, asl tahlil qayta ishlatildi (LLM chaqirilmadi). */
export interface CreativeReuse {
  id: string | null
  asos_hisobot: string
  qayta_ishlatildi: boolean
  moslik: { sabab: string | null; ball: number }
  tejaldi: { llm_chaqiruvlar: number; narx_usd: number; vaqt_ms: number }
}

export interface Report {
  kreativ?: CreativeReuse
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
    izoh_matn?: string // post matni (caption): video va rasm hisobotlarida
    video_qolda?: string // video tahlil qilinmadi: sababi (faqat matn va muqova tekshirildi)
    video_sabab?: 'api_bermadi' | 'yuklanmadi' | 'tahlil_xatosi' // api_bermadi: Instagram faylni bermadi
  }
  ogohlantirish: string
  rejim: {
    llm: string
    llm_xato: string | null
    model: string | null
    foto_oqish?: string | null
    chetga_chiqdi?: boolean
    provayder?: string // "Claude" | "Lokal: <model>" | "Qoidalar" | "Qoidalar (zaxira)"
    llm_model?: string | null
    zaxira_sababi?: string
  }
  matn_manbasi?: string
  korib_chiqish: Review[]
  qoidalar_versiyasi?: string // hisobot qaysi qoidalar versiyasi bilan yaratilgan ("v5 (2026-12-03)")
  yashirin_reklama?: NativeCheck | null // video: native integratsiya belgilari

  matn: string
  til: string
  kategoriya: string
  kategoriyalar: string[]
  kategoriya_ballari: Record<string, number>
  daraja: Severity
  reklama_ehtimoli: 'reklama' | 'noaniq' | 'reklama_emas' | 'yashirin_reklama_ehtimoli'
  reklama_ehtimoli_sabab: string[]
  topilmalar: Finding[]
  sanksiya: Sanction | null
  eslatmalar: Note[]
  aralash_alifbo_sozlar: string[]
  kanal: string | null
  kanal_turi: string | null
  sana: string
  sana_manbasi: string
  vaqt_ms: number
  ocr?: Ocr
  llm?: Record<string, unknown>
  video?: VideoInfo
  taxminlar?: Guess[] // tekshirilmagan LLM taxminlari
}

/** Video tahlili (POST /api/analyze/video). Kadr rasmi: /api/reports/{id}/kadr/{indeks}?belgilangan=1 */
export interface VideoInfo {
  davomiylik_s: number
  fps: number
  olcham: [number, number]
  jami_kadrlar: number
  olingan_kadrlar: number
  kadrlar: { indeks: number; vaqt_s: number; sahna_almashdi: boolean; satrlar: number }[]
  satrlar: { matn: string; birinchi_vaqt_s: number; kadrlar: number[] }[]
  ocr_vaqt_ms: number
  nutq: Speech | null
  nutq_holati?: string
  video_turi?: 'toliq_reklama' | 'ichida_reklama_bor' | 'reklama_yoq' | null
  qismlar_manbasi?: 'claude' | 'ollama' | 'deepseek' | 'butun_video'
  reklama_qismlari?: AdSegment[]
  bosqichlar_ms?: Record<string, number>
  kesh?: boolean
}

export interface Speech {
  til: string | null
  manba: string
  segmentlar: { boshlanish: number; tugash: number; matn: string }[]
}

export interface AdSegment {
  indeks: number
  boshlanish_s: number
  tugash_s: number
  reklama_beruvchi: string | null
  reklama_belgisi: { bor: boolean | null; iqtibos: string | null }
  davolar: { iqtibos: string; manba: 'nutq' | 'kadr'; vaqt_s: number | null; turi: string; tasdiqlandi: boolean }[]
  izoh: string
  ishonch: number | null
  daraja: Severity
  topilmalar: number[] // hisobot.topilmalar indekslari
}

/** LLM taklif qilgan, lekin qo'riqchidan o'tmagan topilma (xavf bahosiga ta'sir qilmaydi). */
export interface Guess {
  qoida_id: string | null
  nomi: string | null
  modda: number | string | null
  llm_darajasi: string | null
  iqtibos: string | null
  parcha: string | null
  izoh: string | null
  muammolar: string[]
  provayder: string | null
  qism?: number // videoda: reklama qismi
}

/** Video fon vazifasi (POST /api/analyze/video?fon=true, GET /api/vazifa/{id}). */
export interface VideoJob {
  id: string
  holat: 'kutilmoqda' | 'ishlamoqda' | 'tayyor' | 'xato'
  bosqich: string
  natija: Report | null
  xato: string | null
  xato_kodi: number | null
}

export interface Health {
  holat: string
  versiya: string
  qoidalar: number
  rejim: { llm: string; llm_xato: string | null; model: string | null; provayder?: string }
  ocr: string
  pdf: boolean
}

export type DecisionStatus = 'korilmagan' | 'tasdiqlangan' | 'rad_etilgan'

/** Tahlillar tarixidagi bitta qator (GET /api/reports). */
export interface HistoryRow {
  id: string
  yaratilgan: string
  kirish_turi: string
  daraja: Severity
  kategoriya: string
  matn: string
  topilmalar: number
  holat: DecisionStatus
  kanal: string | null
}

export interface ChannelScan {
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
    daraja: Partial<Record<Severity, number>>
    qoidabuzarlik_ulushi: number
    xavf_balli: number
    qoidalar: Record<string, number>
    takroriy_shoshirish: { ibora: string; kunlar_soni: number; kunlar: string[]; postlar: string[]; izoh: string }[]
    eng_ogir: { havola: string | null; sana: string; daraja: Severity; qoidalar: string[]; matn: string }[]
    postlar_royxati: {
      havola: string | null
      sana: string
      daraja: Severity
      qoidalar: string[]
      reklama_ehtimoli: string
      matn: string
    }[]
  } | null
}

export interface BenchmarkMode {
  rejim: 'none' | 'local' | 'claude' | 'claude_only' | 'deepseek'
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
  rejimlar: BenchmarkMode[]
}
