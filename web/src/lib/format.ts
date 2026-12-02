import type { Daraja, Sanksiya } from './types'

/** 30800000 -> "30 800 000" (bo'sh joy bilan, o'zbekcha uslub). */
export function son(n: number): string {
  return Math.round(n)
    .toString()
    .replace(/\B(?=(\d{3})+(?!\d))/g, ' ')
}

function oraliq(a: number, b: number, f: (n: number) => string) {
  return a === b ? f(a) : `${f(a)} – ${f(b)}`
}

export function jarimaSom(s: Sanksiya): string {
  return `${oraliq(s.som[0], s.som[1], son)} so'm`
}

export function jarimaBhm(s: Sanksiya): string {
  return `${oraliq(s.bhm[0], s.bhm[1], String)} BHM`
}

/** ISO vaqt (UTC) -> mahalliy vaqt: "KK.OO.YYYY SS:DD". */
export function vaqt(iso: string): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  const p = (n: number) => String(n).padStart(2, '0')
  return `${p(d.getDate())}.${p(d.getMonth() + 1)}.${d.getFullYear()} ${p(d.getHours())}:${p(d.getMinutes())}`
}

/** "YYYY-OO-KK" -> "KK.OO.YYYY". */
export function sana(s: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s)
  return m ? `${m[3]}.${m[2]}.${m[1]}` : s
}

export const DARAJA_MATN: Record<Daraja, { nomi: string; tavsif: string }> = {
  QIZIL: { nomi: 'QIZIL', tavsif: 'Qonunda aniq taqiqlangan' },
  SARIQ: { nomi: 'SARIQ', tavsif: "Shubhali: dalil so'ralsin" },
  YASHIL: { nomi: 'YASHIL', tavsif: 'Qoidabuzarlik topilmadi' },
}

export const DARAJA_TARTIB: Record<Daraja, number> = { QIZIL: 3, SARIQ: 2, YASHIL: 1 }

export const LLM_REJIM: Record<string, string> = {
  none: "LLM'siz",
  local: '+ Ollama (lokal)',
  claude: '+ Claude',
  claude_only: 'Faqat Claude',
  deepseek: '+ DeepSeek',
}

export const KIRISH_TURI: Record<string, string> = {
  matn: 'Matn',
  rasm: 'Rasm',
  havola: 'Havola',
  video: 'Video',
}

export const MANBA_TURI: Record<string, string> = {
  tg_uchinchi_tomon: 'Telegram: boshqa kanaldagi reklama',
  tg_oz_kanali: "Telegram: sotuvchining o'z kanali",
  bloger: 'Bloger posti',
  banner: 'Banner yoki tashqi reklama',
  sayt: 'Veb-sayt',
  instagram_skrinshot: 'Instagram skrinshoti',
}

export const QAROR_HOLATI: Record<string, string> = {
  korilmagan: "Ko'rilmagan",
  tasdiqlangan: 'Tasdiqlangan',
  rad_etilgan: 'Rad etilgan',
}

/** 0.851 -> "85%" */
export function foiz(x: number | null | undefined, kasr = 0): string {
  return x === null || x === undefined ? '—' : `${(x * 100).toFixed(kasr)}%`
}

/** Soniya -> "1:05" */
export function davomiylik(s: number): string {
  const m = Math.floor(s / 60)
  return `${m}:${String(Math.floor(s % 60)).padStart(2, '0')}`
}

export function bayt(n: number): string {
  if (n < 1024 * 1024) return `${Math.max(1, Math.round(n / 1024))} KB`
  return `${(n / 1024 / 1024).toFixed(1)} MB`
}

export const TIL: Record<string, string> = {
  uz_latn: "O'zbek (lotin)",
  uz_cyrl: "O'zbek (kirill)",
  ru: 'Rus',
  aralash: 'Aralash',
}

/** "hozirgina", "12 daqiqa oldin", "3 soat oldin", "kecha 14:20", aks holda to'liq sana. */
export function nisbiyVaqt(iso: string, hozir = Date.now()): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  const daq = Math.floor((hozir - d.getTime()) / 60_000)
  if (daq < 1) return 'hozirgina'
  if (daq < 60) return `${daq} daqiqa oldin`
  if (daq < 6 * 60) return `${Math.floor(daq / 60)} soat oldin`
  const p = (n: number) => String(n).padStart(2, '0')
  const soat = `${p(d.getHours())}:${p(d.getMinutes())}`
  if (kunFarqi(d, hozir) === 0) return `bugun ${soat}`
  if (kunFarqi(d, hozir) === 1) return `kecha ${soat}`
  return vaqt(iso)
}

/** Necha kun oldin (kalendar bo'yicha). */
export function kunFarqi(d: Date, hozir = Date.now()): number {
  const a = new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime()
  const h = new Date(hozir)
  const b = new Date(h.getFullYear(), h.getMonth(), h.getDate()).getTime()
  return Math.round((b - a) / 86_400_000)
}

/** 214000 -> "214 ming", 1250000 -> "1,3 mln". */
export function qisqaSon(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1).replace('.', ',').replace(',0', '')} mln`
  if (n >= 10_000) return `${Math.round(n / 1000)} ming`
  return son(n)
}
