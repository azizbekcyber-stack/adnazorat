// Qamrov: ko'rishlar soni (yo'q bo'lsa obunachilar). Navbat tartibi uchun; xavf darajasini o'zgartirmaydi.
import { shortNumber } from '../lib/format'
import type { Reach } from '../lib/monitoring'

function reachText(r?: Reach | null): string | null {
  if (!r || r.son == null) return null
  const main = r.turi === 'korishlar' ? `${shortNumber(r.son)} ko'rish` : `${shortNumber(r.son)} obunachi`
  const more = [r.layklar != null ? `${shortNumber(r.layklar)} layk` : '', r.izohlar != null ? `${shortNumber(r.izohlar)} izoh` : '']
    .filter(Boolean)
    .join(' · ')
  return more ? `${main} · ${more}` : main
}

export function ReachLabel({ r, className = '' }: { r?: Reach | null; className?: string }) {
  const t = reachText(r)
  if (!t) return null
  return (
    <span className={`text-slate-500 ${className}`} title={r?.turi === 'obunachilar' ? "Post ko'rishlari yo'q: akkaunt obunachilari" : "Post ko'rishlari"}>
      Qamrov: {t}
    </span>
  )
}
