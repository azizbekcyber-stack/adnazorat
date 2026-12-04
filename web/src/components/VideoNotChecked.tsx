// Video tahlil qilinmagan natija (Instagram faylni bermadi yoki yuklanmadi): tepada aniq sariq banner va ekrandan
// yozib tekshirish tugmasi (Tekshirish -> Video tabi, havola va kanal bilan).
import { Link } from 'react-router'
import type { Report } from '../lib/types'

export const API_NO_FILE =
  "Instagram bu video faylni bermadi (musiqa yoki yuklab olish o'chirilgan). Faqat post matni va muqova tekshirildi."

export function VideoNotChecked({ h }: { h: Report }) {
  const d = h.dalil
  if (h.kirish_turi === 'video' || !d.video_qolda) return null
  const api = d.video_sabab === 'api_bermadi' || d.video_qolda.startsWith('Instagram API')
  const q = new URLSearchParams({ tur: 'video', yozish: '1' })
  if (d.havola) q.set('havola', d.havola)
  if (h.kanal) q.set('kanal', h.kanal)
  return (
    <div role="alert" className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-950">
      <p className="min-w-0 flex-1 basis-80 font-medium">{api ? API_NO_FILE : d.video_qolda}</p>
      <Link
        to={`/tekshirish?${q.toString()}`}
        className="shrink-0 rounded-lg bg-amber-600 px-3 py-1.5 text-sm font-semibold text-white hover:bg-amber-700"
      >
        Ekrandan yozib tekshirish →
      </Link>
    </div>
  )
}
