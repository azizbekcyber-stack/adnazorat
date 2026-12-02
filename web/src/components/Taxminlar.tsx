// Tekshirilmagan LLM taxminlari: qo'riqchidan o'tmagan (qoida, modda yoki iqtibos tasdiqlanmagan) topilmalar.
// Xavf darajasi, topilmalar soni va jarimaga ta'sir qilmaydi (lider qarori); yig'ilgan holda, alohida ko'rsatiladi.
import type { Taxmin } from '../lib/types'

export function Taxminlar({ taxminlar }: { taxminlar?: Taxmin[] }) {
  if (!taxminlar || taxminlar.length === 0) return null
  return (
    <details className="rounded-2xl border border-dashed border-slate-300 bg-white p-4 text-sm">
      <summary className="cursor-pointer font-semibold text-slate-700">
        Tekshirilmagan taxminlar (xavf bahosiga ta'sir qilmaydi) · {taxminlar.length}
      </summary>
      <p className="mt-2 text-xs text-slate-500">
        LLM taklif qildi, lekin qoida, modda yoki iqtibos qonun matnida tasdiqlanmadi. Daraja, topilmalar va jarimaga
        kirmaydi; inspektor xohlasa tekshiradi.
      </p>
      <ul className="mt-3 space-y-3">
        {taxminlar.map((t, i) => (
          <li key={i} className="border-l-2 border-slate-200 pl-3 text-slate-600">
            <div className="font-medium text-slate-800">
              {t.qoida_id}
              {t.nomi && `: ${t.nomi}`}
              {t.modda != null && <span className="text-slate-500"> · LLM: {t.modda}-m.</span>}
              {t.provayder && <span className="text-slate-400"> · {t.provayder}</span>}
            </div>
            {t.parcha && <div className="mt-0.5">«{t.parcha}»</div>}
            {t.izoh && <div className="mt-0.5">{t.izoh}</div>}
            {t.muammolar.length > 0 && (
              <div className="mt-1 text-xs text-slate-500">Nega tasdiqlanmadi: {t.muammolar.join('; ')}</div>
            )}
          </li>
        ))}
      </ul>
    </details>
  )
}
