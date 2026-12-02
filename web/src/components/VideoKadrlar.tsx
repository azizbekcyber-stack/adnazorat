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

      {v.reklama_qismlari && <ReklamaQismlari hisobot={h} tanlangan={tanlangan} tanla={tanla} />}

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
          {v.nutq === null && (
            <p className="mt-2 text-xs text-slate-500">
              Nutq o'qilmadi{v.nutq_holati ? ` (${v.nutq_holati})` : ''}: faqat ekrandagi yozuvlar tekshirildi.
            </p>
          )}
        </div>
      )}
      {v.nutq && v.nutq.segmentlar.length > 0 && (
        <div>
          <div className="mb-2 text-xs font-semibold tracking-wide text-slate-500 uppercase">
            Nutq ({v.nutq.til ?? 'til noma\'lum'}, {v.nutq.manba})
          </div>
          <ul className="max-h-64 space-y-1 overflow-y-auto text-sm">
            {v.nutq.segmentlar.map((s, i) => (
              <li key={i} className="flex items-baseline gap-3 rounded bg-white px-2 py-1">
                <span className="w-10 shrink-0 font-mono text-xs text-slate-500">{davomiylik(s.boshlanish)}</span>
                <span className="flex-1">{s.matn}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}

const VIDEO_TURI: Record<string, string> = {
  toliq_reklama: "Butunlay reklama roligi",
  ichida_reklama_bor: 'Ichida reklama bor',
  reklama_yoq: "Reklama topilmadi",
}

/** Reklama qismlari vaqt chizig'ida (Claude topgan va kodda tekshirilgan yoki butun video bitta qism). */
function ReklamaQismlari({ hisobot: h, tanlangan, tanla }: Props) {
  const v = h.video!
  const qismlar = v.reklama_qismlari ?? []
  const uzunlik = Math.max(1, v.davomiylik_s)
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
        <span className="font-semibold tracking-wide uppercase">Reklama qismlari</span>
        {v.video_turi && <span className="rounded bg-slate-100 px-1.5 py-0.5">{VIDEO_TURI[v.video_turi] ?? v.video_turi}</span>}
        <span>
          {v.qismlar_manbasi === 'claude'
            ? 'Claude topdi, kodda tekshirildi'
            : v.qismlar_manbasi === 'ollama'
              ? 'Lokal model topdi, kodda tekshirildi'
              : v.qismlar_manbasi === 'deepseek'
                ? 'DeepSeek topdi, kodda tekshirildi'
              : 'Butun video bitta qism'}
        </span>
        {v.kesh && <span className="rounded bg-slate-100 px-1.5 py-0.5">keshdan</span>}
      </div>

      <div className="relative h-6 w-full overflow-hidden rounded bg-slate-100" aria-label="Vaqt chizig'i">
        {qismlar.map((q) => (
          <div
            key={q.indeks}
            title={`${davomiylik(q.boshlanish_s)}–${davomiylik(q.tugash_s)}`}
            className={`absolute top-0 h-full opacity-80 ${DARAJA_KLASS[q.daraja].fon}`}
            style={{ left: `${(q.boshlanish_s / uzunlik) * 100}%`, width: `${Math.max(0.8, ((q.tugash_s - q.boshlanish_s) / uzunlik) * 100)}%` }}
          />
        ))}
        {h.topilmalar.map((t) =>
          t.vaqt_s == null ? null : (
            <button
              key={t.id}
              type="button"
              onClick={() => tanla(t.id)}
              title={`${t.id} · ${davomiylik(t.vaqt_s)}`}
              className={`absolute top-0 h-full w-1 ${tanlangan === t.id ? 'bg-slate-900' : 'bg-slate-700/60'}`}
              style={{ left: `${(t.vaqt_s / uzunlik) * 100}%` }}
            />
          ),
        )}
      </div>

      {qismlar.length === 0 && <p className="text-sm text-slate-500">Videoda reklama qismi topilmadi.</p>}
      <ol className="space-y-2">
        {qismlar.map((q) => (
          <li key={q.indeks} className="rounded-lg border border-slate-200 bg-white p-3 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-xs font-semibold">
                {davomiylik(q.boshlanish_s)}–{davomiylik(q.tugash_s)}
              </span>
              <span className={`rounded px-1.5 text-xs font-semibold ${DARAJA_KLASS[q.daraja].fon} ${DARAJA_KLASS[q.daraja].matn}`}>
                {q.daraja}
              </span>
              {q.reklama_beruvchi && <span className="font-medium">{q.reklama_beruvchi}</span>}
              {q.reklama_belgisi.bor === true && (
                <span className="text-xs text-emerald-700">reklama belgisi: «{q.reklama_belgisi.iqtibos}»</span>
              )}
              {q.reklama_belgisi.bor === false && <span className="text-xs font-semibold text-amber-700">reklama belgisi yo'q</span>}
              <span className="ml-auto flex gap-1">
                {q.topilmalar.map((i) => {
                  const t = h.topilmalar[i]
                  return t ? (
                    <button
                      key={t.id}
                      type="button"
                      onClick={() => tanla(t.id)}
                      className={`rounded px-1.5 text-xs font-semibold ${DARAJA_KLASS[t.daraja].fon} ${DARAJA_KLASS[t.daraja].matn}`}
                    >
                      {t.id}
                    </button>
                  ) : null
                })}
              </span>
            </div>
            {q.izoh && <p className="mt-1 text-slate-600">{q.izoh}</p>}
            {q.davolar.length > 0 && (
              <ul className="mt-1 space-y-0.5 text-xs text-slate-600">
                {q.davolar.map((d, i) => (
                  <li key={i}>
                    <span className="font-mono">{d.vaqt_s != null ? davomiylik(d.vaqt_s) : '—'}</span> ({d.manba}): «{d.iqtibos}»
                    {!d.tasdiqlandi && <span className="ml-1 text-amber-700">matnda tasdiqlanmadi</span>}
                  </li>
                ))}
              </ul>
            )}
          </li>
        ))}
      </ol>
    </div>
  )
}
