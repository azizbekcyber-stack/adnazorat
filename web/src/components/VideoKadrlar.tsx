// Video natijasi: kadrlar lentasi (topilma tanlansa, uning kadrlari ajraladi) va videoda o'qilgan yozuvlar.
import { DARAJA_KLASS } from '../lib/daraja'
import { davomiylik } from '../lib/format'
import type { Hisobot } from '../lib/types'
import { videoKadrlari } from '../lib/video'

interface Props {
  hisobot: Hisobot
  tanlangan: string | null
  tanla: (id: string) => void
}

export function VideoKadrlar({ hisobot: h, tanlangan, tanla }: Props) {
  const v = h.video
  if (!v) return null
  const kadrlar = videoKadrlari(h)
  const [w, hh] = v.olcham ?? [16, 9]

  return (
    <div className="space-y-4">
      <div className="text-xs text-slate-500">
        {davomiylik(v.davomiylik_s)} · {v.olingan_kadrlar} ta kadr tekshirildi (jami {v.jami_kadrlar})
      </div>

      <ol className="flex snap-x gap-3 overflow-x-auto pb-2">
        {kadrlar.map((k) => {
          const faol = tanlangan !== null && k.topilmalar.includes(tanlangan)
          const sonik = tanlangan !== null && !faol
          return (
            <li
              key={k.indeks}
              className={`w-44 shrink-0 snap-start overflow-hidden rounded-lg border bg-white transition ${
                faol ? 'border-slate-900 ring-2 ring-slate-900/40' : 'border-slate-200'
              } ${sonik ? 'opacity-40' : ''}`}
            >
              {k.rasm ? (
                <a href={k.rasm} target="_blank" rel="noreferrer" title="Kadrni kattalashtirish">
                  <img
                    src={k.rasm}
                    alt={`Kadr ${davomiylik(k.vaqt_s)}`}
                    loading="lazy"
                    style={{ aspectRatio: `${w} / ${hh}` }}
                    className="w-full bg-slate-100 object-cover"
                  />
                </a>
              ) : (
                <div
                  style={{ aspectRatio: `${w} / ${hh}` }}
                  className="flex items-center justify-center bg-slate-100 text-xs text-slate-400"
                >
                  kadr {k.indeks + 1}
                </div>
              )}
              <div className="flex items-center gap-1.5 p-2">
                <span className="font-mono text-xs font-semibold">{davomiylik(k.vaqt_s)}</span>
                <span className="ml-auto flex flex-wrap justify-end gap-1">
                  {k.topilmalar.map((id) => {
                    const t = h.topilmalar.find((x) => x.id === id)!
                    return (
                      <button
                        key={id}
                        type="button"
                        onClick={() => tanla(id)}
                        className={`rounded px-1.5 text-xs font-semibold ${DARAJA_KLASS[t.daraja].fon} ${DARAJA_KLASS[t.daraja].matn}`}
                      >
                        {id}
                      </button>
                    )
                  })}
                </span>
              </div>
            </li>
          )
        })}
      </ol>

      {v.satrlar.length > 0 && (
        <div>
          <div className="mb-2 text-xs font-semibold tracking-wide text-slate-500 uppercase">Videoda o'qilgan yozuvlar</div>
          <ul className="space-y-1 text-sm">
            {v.satrlar.map((s, i) => (
              <li key={i} className="flex items-baseline gap-3 rounded bg-white px-2 py-1">
                <span className="w-10 shrink-0 font-mono text-xs text-slate-500">{davomiylik(s.birinchi_vaqt_s)}</span>
                <span className="flex-1">{s.matn}</span>
                <span className="shrink-0 text-xs text-slate-400">{s.kadrlar.length} kadr</span>
              </li>
            ))}
          </ul>
          {v.nutq === null && <p className="mt-2 text-xs text-slate-500">Ovoz tahlil qilinmaydi, faqat ekrandagi yozuvlar.</p>}
        </div>
      )}
    </div>
  )
}
