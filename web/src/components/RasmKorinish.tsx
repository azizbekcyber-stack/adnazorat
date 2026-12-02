// Rasm ustida topilma ramkalari. SVG viewBox = rasmning asl o'lchami, masshtabni brauzer qiladi (docs/14, 6-bo'lim).
import { useState } from 'react'
import { DARAJA_TARTIB } from '../lib/format'
import type { Hisobot, Ramka } from '../lib/types'

const CHIZIQ: Record<string, string> = { QIZIL: 'var(--color-qizil)', SARIQ: 'var(--color-sariq)', YASHIL: 'var(--color-yashil)' }

interface Props {
  hisobot: Hisobot
  src: string
  tanlangan: string | null
  tanla: (id: string) => void
}

export function RasmKorinish({ hisobot, src, tanlangan, tanla }: Props) {
  const [olcham, setOlcham] = useState<[number, number] | null>(null)
  const [w, h] = olcham ?? hisobot.ocr?.olcham ?? [0, 0]
  const ocr = hisobot.ocr

  // Og'ir topilma ramkasi ustda chizilsin: avval SARIQ, keyin QIZIL.
  const ramkalar = hisobot.topilmalar
    .flatMap((t) => (t.rasmdagi_joylar ?? []).map((r) => ({ t, r })))
    .sort((a, b) => DARAJA_TARTIB[a.t.daraja] - DARAJA_TARTIB[b.t.daraja])

  const nuqtalar = (r: Ramka) => r.map(([x, y]) => `${x},${y}`).join(' ')
  const chiziq = Math.max(2, Math.round(Math.max(w, h) / 300))

  return (
    <div className="space-y-4">
      <div className="relative overflow-hidden rounded-lg border border-slate-200 bg-slate-100">
        <img
          src={src}
          alt="Tekshirilgan reklama rasmi"
          className="block h-auto w-full"
          onLoad={(e) => setOlcham([e.currentTarget.naturalWidth, e.currentTarget.naturalHeight])}
        />
        {w > 0 && (
          <svg viewBox={`0 0 ${w} ${h}`} className="absolute inset-0 size-full" preserveAspectRatio="none">
            {ramkalar.map(({ t, r }, i) => {
              const faol = tanlangan === null || tanlangan === t.id
              return (
                <polygon
                  key={i}
                  points={nuqtalar(r)}
                  fill={CHIZIQ[t.daraja]}
                  fillOpacity={tanlangan === t.id ? 0.18 : 0.06}
                  stroke={CHIZIQ[t.daraja]}
                  strokeWidth={chiziq}
                  strokeDasharray={t.daraja === 'SARIQ' ? `${chiziq * 4} ${chiziq * 2}` : undefined}
                  opacity={faol ? 1 : 0.35}
                  className="cursor-pointer"
                  onClick={() => tanla(t.id)}
                >
                  <title>
                    {t.id}: {t.nomi}
                  </title>
                </polygon>
              )
            })}
          </svg>
        )}
      </div>

      {ocr && (
        <div>
          <div className="mb-2 flex flex-wrap items-baseline gap-x-3 text-xs font-semibold tracking-wide text-slate-500 uppercase">
            <span>OCR o'qigan satrlar</span>
            <span className="font-normal normal-case">
              {ocr.satrlar.length} satr · {Math.round(ocr.vaqt_ms)} ms
              {ocr.oqilmagan_bloklar > 0 && ` · o'qilmagan bloklar: ${ocr.oqilmagan_bloklar}`}
            </span>
          </div>
          <ol className="space-y-1 text-sm">
            {ocr.satrlar.map((s, i) => {
              const mayda = ocr.mayda_satrlar.includes(i)
              return (
                <li key={i} className="flex items-baseline gap-2 rounded bg-white px-2 py-1">
                  <span className="w-5 shrink-0 text-right text-xs text-slate-400">{i + 1}</span>
                  <span className={`flex-1 ${mayda ? 'text-xs' : ''}`}>{s.matn}</span>
                  {mayda && (
                    <span className="shrink-0 rounded bg-sariq-bg px-1.5 text-xs font-semibold text-sariq">mayda shrift</span>
                  )}
                  <span className="shrink-0 text-xs text-slate-400">{Math.round(s.ishonch * 100)}%</span>
                </li>
              )
            })}
          </ol>
        </div>
      )}
    </div>
  )
}
