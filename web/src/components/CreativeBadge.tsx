// "Kreativ #… asosida, tahlil qayta ishlatildi": post ma'lum reklamaga (kreativga) mos keldi, LLM chaqirilmadi,
// asl tahlil topilmalari qo'riqchidan qayta o'tdi (har iqtibos shu postda topildi). KREATIV=1.
import { Link } from 'react-router'
import type { CreativeReuse } from '../lib/types'

export function CreativeBadge({ k }: { k?: CreativeReuse }) {
  if (!k?.qayta_ishlatildi) return null
  return (
    <div role="note" className="rounded-xl border border-purple-200 bg-purple-50 px-4 py-3 text-sm text-purple-950">
      <b>
        Kreativ{' '}
        {k.id ? (
          <Link to={`/kreativ/${encodeURIComponent(k.id)}`} className="underline">
            #{k.id}
          </Link>
        ) : (
          '#—'
        )}{' '}
        asosida, tahlil qayta ishlatildi.
      </b>{' '}
      Asl tahlil:{' '}
      <Link to={`/natija/${k.asos_hisobot}`} className="underline">
        {k.asos_hisobot}
      </Link>
      {k.moslik.sabab ? ` (${k.moslik.sabab})` : ''}. Har topilma iqtibosi shu postda qayta tekshirildi; reklama belgisi va akkaunt
      egasi shu post uchun alohida baholandi. Tejaldi: {k.tejaldi.llm_chaqiruvlar} ta LLM chaqiruvi, ${k.tejaldi.narx_usd}, ~
      {(k.tejaldi.vaqt_ms / 1000).toFixed(1)} s.
    </div>
  )
}
