// Reklama matni: topilma parchalari daraja rangida belgilanadi. Belgi bosilsa, shu topilma kartasi tanlanadi.
import { useMemo } from 'react'
import { asosiy, bolaklarga } from '../lib/belgilash'
import type { Hisobot } from '../lib/types'
import { DARAJA_KLASS } from '../lib/daraja'

interface Props {
  hisobot: Hisobot
  tanlangan: string | null
  tanla: (id: string) => void
}

export function BelgilanganMatn({ hisobot, tanlangan, tanla }: Props) {
  const bolaklar = useMemo(() => bolaklarga(hisobot), [hisobot])

  return (
    <p className="text-lg leading-9 break-words whitespace-pre-wrap">
      {bolaklar.map((b, i) => {
        const a = asosiy(b.belgilar)
        if (!a) return <span key={i}>{b.matn}</span>
        const ids = b.belgilar.map((x) => x.id)
        const sonik = tanlangan !== null && !ids.includes(tanlangan)
        const rang = a.daraja ? DARAJA_KLASS[a.daraja].mark : 'bg-slate-200 decoration-slate-500'
        // Dalil (missing topilma): fonsiz, faqat punktir chiziq. Parcha: fon + chiziq.
        const uslub = a.dalil
          ? `underline decoration-dashed decoration-2 underline-offset-4 ${rang.split(' ')[1]}`
          : `${rang} underline decoration-2 underline-offset-4`
        const bosh = tanlangan !== null && ids.includes(tanlangan) ? 'ring-2 ring-slate-900/60' : ''
        return (
          <mark
            key={i}
            role="button"
            tabIndex={0}
            title={ids.join(', ')}
            onClick={() => tanla(a.id)}
            onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && (e.preventDefault(), tanla(a.id))}
            className={`cursor-pointer rounded px-0.5 text-inherit transition ${uslub} ${bosh} ${sonik ? 'opacity-40' : ''}`}
          >
            {b.matn}
          </mark>
        )
      })}
    </p>
  )
}
