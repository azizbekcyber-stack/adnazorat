import type { Severity, Sanction } from './types'

/** 30800000 -> "30 800 000" (bo'sh joy bilan, o'zbekcha uslub). */
export function num(n: number): string {
  return Math.round(n)
    .toString()
    .replace(/\B(?=(\d{3})+(?!\d))/g, ' ')
}

function range(a: number, b: number, f: (n: number) => string) {
  return a === b ? f(a) : `${f(a)} – ${f(b)}`
}

export function fineSom(s: Sanction): string {
  return `${range(s.som[0], s.som[1], num)} so'm`
}

export function fineBhm(s: Sanction): string {
  return `${range(s.bhm[0], s.bhm[1], String)} BHM`
}

/** ISO vaqt (UTC) -> mahalliy vaqt: "KK.OO.YYYY SS:DD". */
export function time(iso: string): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  const p = (n: number) => String(n).padStart(2, '0')
  return `${p(d.getDate())}.${p(d.getMonth() + 1)}.${d.getFullYear()} ${p(d.getHours())}:${p(d.getMinutes())}`
}

/** "YYYY-OO-KK" -> "KK.OO.YYYY". */
export function date(s: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s)
  return m ? `${m[3]}.${m[2]}.${m[1]}` : s
}

export const SEVERITY_TEXT: Record<Severity, { label: string; description: string }> = {
  QIZIL: { label: 'QIZIL', description: 'Qonunda aniq taqiqlangan' },
  SARIQ: { label: 'SARIQ', description: "Shubhali: dalil so'ralsin" },
  YASHIL: { label: 'YASHIL', description: 'Qoida buzilishi belgisi topilmadi' },
}

export const SEVERITY_ORDER: Record<Severity, number> = { QIZIL: 3, SARIQ: 2, YASHIL: 1 }

export const LLM_MODE: Record<string, string> = {
  none: "LLM'siz",
  local: '+ Ollama (lokal)',
  claude: '+ Claude',
  claude_only: 'Faqat Claude',
  deepseek: '+ DeepSeek',
}

export const INPUT_KIND: Record<string, string> = {
  matn: 'Matn',
  rasm: 'Rasm',
  havola: 'Havola',
  video: 'Video',
}

export const SOURCE_KIND: Record<string, string> = {
  tg_uchinchi_tomon: 'Telegram: boshqa kanaldagi reklama',
  tg_oz_kanali: "Telegram: sotuvchining o'z kanali",
  bloger: 'Bloger posti',
  banner: 'Banner yoki tashqi reklama',
  sayt: 'Veb-sayt',
  instagram_skrinshot: 'Instagram skrinshoti',
}

export const DECISION_STATUS: Record<string, string> = {
  korilmagan: "Ko'rilmagan",
  tasdiqlangan: 'Tasdiqlangan',
  rad_etilgan: 'Rad etilgan',
}

/** 0.851 -> "85%" */
export function percent(x: number | null | undefined, fraction = 0): string {
  return x === null || x === undefined ? '—' : `${(x * 100).toFixed(fraction)}%`
}

/** Soniya -> "1:05" */
export function duration(s: number): string {
  if (!Number.isFinite(s) || s < 0) return 'aniqlanmadi' // e.g. a browser recording without duration metadata
  const m = Math.floor(s / 60)
  return `${m}:${String(Math.floor(s % 60)).padStart(2, '0')}`
}

export function bytes(n: number): string {
  if (n < 1024 * 1024) return `${Math.max(1, Math.round(n / 1024))} KB`
  return `${(n / 1024 / 1024).toFixed(1)} MB`
}

export const LANGUAGE: Record<string, string> = {
  uz_latn: "O'zbek (lotin)",
  uz_cyrl: "O'zbek (kirill)",
  ru: 'Rus',
  aralash: 'Aralash',
}

/** "hozirgina", "12 daqiqa oldin", "3 soat oldin", "kecha 14:20", aks holda to'liq sana. */
export function relativeTime(iso: string, now = Date.now()): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  const mins = Math.floor((now - d.getTime()) / 60_000)
  if (mins < 1) return 'hozirgina'
  if (mins < 60) return `${mins} daqiqa oldin`
  if (mins < 6 * 60) return `${Math.floor(mins / 60)} soat oldin`
  const p = (n: number) => String(n).padStart(2, '0')
  const hours = `${p(d.getHours())}:${p(d.getMinutes())}`
  if (dayDiff(d, now) === 0) return `bugun ${hours}`
  if (dayDiff(d, now) === 1) return `kecha ${hours}`
  return time(iso)
}

/** Necha kun oldin (kalendar bo'yicha). */
export function dayDiff(d: Date, now = Date.now()): number {
  const a = new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime()
  const h = new Date(now)
  const b = new Date(h.getFullYear(), h.getMonth(), h.getDate()).getTime()
  return Math.round((b - a) / 86_400_000)
}

/** 214000 -> "214 ming", 1250000 -> "1,3 mln". */
export function shortNumber(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1).replace('.', ',').replace(',0', '')} mln`
  if (n >= 10_000) return `${Math.round(n / 1000)} ming`
  return num(n)
}

/** Mahalliy vaqt: bugun bo'lsa "22:54", aks holda sana bilan. */
export function localTime(iso: string | null | undefined): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  const hm = d.toLocaleTimeString('uz', { hour: '2-digit', minute: '2-digit' })
  return d.toDateString() === new Date().toDateString() ? hm : `${d.toLocaleDateString('uz')} ${hm}`
}
