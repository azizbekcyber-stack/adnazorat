import { useState } from 'react'
import { DARAJA_KLASS } from '../lib/daraja'
import { davomiylik, jarimaBhm, jarimaSom, sana } from '../lib/format'
import type { KoribChiqish, Qaror, Topilma } from '../lib/types'
import { kadrVaqtlari } from '../lib/video'
import { DarajaBelgi } from './DarajaBelgi'
import { IqtibosBlok, Iqtiboslar } from './Iqtiboslar'
import { Strelka } from './ui'

interface Props {
  topilma: Topilma
  qaror: KoribChiqish | undefined
  tanlangan: boolean
  tanla: () => void
  qarorBer: (qaror: Qaror, izoh?: string) => Promise<void>
}

export function TopilmaKarta({ topilma: t, qaror, tanlangan, tanla, qarorBer }: Props) {
  const k = DARAJA_KLASS[t.daraja]
  const [yuborilmoqda, setYuborilmoqda] = useState<Qaror | null>(null)
  const [xato, setXato] = useState<string | null>(null)
  const [izoh, setIzoh] = useState('')

  async function bos(q: Qaror) {
    setYuborilmoqda(q)
    setXato(null)
    try {
      await qarorBer(q, izoh.trim() || undefined)
    } catch (e) {
      setXato(e instanceof Error ? e.message : String(e))
    } finally {
      setYuborilmoqda(null)
    }
  }

  return (
    <article
      id={`topilma-${t.id}`}
      onClick={tanla}
      className={`scroll-mt-24 rounded-xl border border-l-8 bg-white shadow-sm transition ${k.chegara} ${
        tanlangan ? 'ring-2 ring-slate-900/50' : ''
      }`}
    >
      {/* Sarlavha */}
      <header className="flex flex-wrap items-start gap-x-3 gap-y-2 border-b border-slate-100 px-5 py-4">
        <span className="mt-0.5 rounded bg-slate-100 px-1.5 py-0.5 font-mono text-xs text-slate-500">{t.id}</span>
        <h3 className="min-w-0 flex-1 text-lg leading-snug font-semibold">{t.nomi}</h3>
        <DarajaBelgi daraja={t.daraja} />
        <div className="w-full text-sm text-slate-500">
          {t.moddalar.map((m) => `${m}-modda`).join(', ')}
          {qaror && (
            <span
              className={`ml-3 rounded px-2 py-0.5 text-xs font-semibold ${
                qaror.qaror === 'tasdiqlash' ? 'bg-slate-900 text-white' : 'bg-slate-200 text-slate-700 line-through'
              }`}
            >
              {qaror.qaror === 'tasdiqlash' ? 'Inspektor tasdiqladi' : 'Inspektor rad etdi'}
            </span>
          )}
        </div>
      </header>

      <div className="space-y-4 px-5 py-4">
        {/* Reklamadagi joy yoki yetishmaydigan narsa */}
        {t.tur === 'match' && t.parchalar.length > 0 && (
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span className="text-slate-500">Reklamada:</span>
            {t.parchalar.map((p, i) => (
              <mark key={i} className={`rounded px-1.5 py-0.5 ${k.mark} text-slate-900`}>
                {p.matn}
              </mark>
            ))}
          </div>
        )}
        {kadrVaqtlari(t).length > 0 && (
          <div className="text-sm text-slate-600">
            <span className="text-slate-500">Videoda:</span>{' '}
            <span className="font-mono">{kadrVaqtlari(t).map(davomiylik).join(', ')}</span>
          </div>
        )}
        {t.tur === 'missing' && (
          <div className={`rounded-lg px-3 py-2 text-sm ${k.fon}`}>
            <span className="font-semibold">Yetishmaydi:</span> {t.yetishmaydi.join(', ')}
            {t.dalil.length > 0 && (
              <span className="text-slate-600"> · qoida nega qo'llandi: {t.dalil.map((d) => `«${d.matn}»`).join(', ')}</span>
            )}
          </div>
        )}

        <Iqtiboslar iqtiboslar={t.iqtiboslar} />

        {t.izoh && <p className="leading-relaxed text-slate-700">{t.izoh}</p>}

        {/* Inspektorga savol: demo'da ko'zga tashlanib tursin */}
        {t.savol && (
          <div className="rounded-lg border border-sky-200 bg-sky-50 px-4 py-3">
            <div className="mb-0.5 text-xs font-semibold tracking-wide text-sky-800 uppercase">Inspektorga savol</div>
            <p className="font-medium text-sky-950">{t.savol}</p>
          </div>
        )}

        {t.tavsiya && (
          <p className="text-sm text-slate-600">
            <span className="font-semibold text-slate-700">Tavsiya:</span> {t.tavsiya}
          </p>
        )}

        {t.sanksiya && (
          <details className="group rounded-lg border border-slate-200">
            <summary className="flex cursor-pointer list-none flex-wrap items-baseline gap-x-3 px-4 py-2.5">
              <span className="text-xs font-semibold tracking-wide text-slate-500 uppercase">Taxminiy jarima</span>
              <span className="text-lg font-bold">{jarimaSom(t.sanksiya)}</span>
              <span className="text-sm text-slate-500">({jarimaBhm(t.sanksiya)})</span>
              <span className="ml-auto inline-flex items-center gap-1 self-center text-xs text-slate-400 group-open:hidden">
                asosi <Strelka className="size-3.5" />
              </span>
            </summary>
            <div className="space-y-2 px-4 pb-3">
              {t.sanksiya.izoh && <p className="text-sm text-slate-600">{t.sanksiya.izoh}</p>}
              {t.sanksiya.iqtiboslar.map((q, i) => (
                <IqtibosBlok key={i} iqtibos={q} />
              ))}
            </div>
          </details>
        )}

        {t.oxshash_qarorlar.length > 0 && (
          <div>
            <div className="mb-2 text-xs font-semibold tracking-wide text-slate-500 uppercase">
              Qo'mitaning o'xshash qarorlari
            </div>
            <ul className="space-y-2">
              {t.oxshash_qarorlar.map((q) => (
                <li key={q.id} className="rounded-lg bg-slate-50 px-3 py-2 text-sm">
                  <div className="font-medium text-slate-800">{q.holat}</div>
                  <div className="text-slate-600">Natija: {q.natija}</div>
                  <div className="mt-0.5 text-xs text-slate-500">
                    {sana(q.sana)} · {q.manba_turi} ·{' '}
                    <Manba manba={q.manba} />
                  </div>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>

      {/* Inspektor qarori */}
      <footer className="no-print flex flex-wrap items-center gap-2 border-t border-slate-100 bg-slate-50/60 px-5 py-3">
        <input
          value={izoh}
          onChange={(e) => setIzoh(e.target.value)}
          onClick={(e) => e.stopPropagation()}
          placeholder="Izoh (ixtiyoriy)"
          className="min-w-40 flex-1 rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm"
        />
        <button
          type="button"
          disabled={yuborilmoqda !== null}
          onClick={(e) => (e.stopPropagation(), bos('tasdiqlash'))}
          className={`rounded-md px-4 py-1.5 text-sm font-semibold disabled:opacity-60 ${
            qaror?.qaror === 'tasdiqlash'
              ? 'bg-slate-900 text-white'
              : 'border border-slate-900 bg-white text-slate-900 hover:bg-slate-100'
          }`}
        >
          {yuborilmoqda === 'tasdiqlash' ? 'Yuborilmoqda…' : '✓ Tasdiqlash'}
        </button>
        <button
          type="button"
          disabled={yuborilmoqda !== null}
          onClick={(e) => (e.stopPropagation(), bos('rad_etish'))}
          className={`rounded-md px-4 py-1.5 text-sm font-semibold disabled:opacity-60 ${
            qaror?.qaror === 'rad_etish'
              ? 'bg-slate-600 text-white'
              : 'border border-slate-400 bg-white text-slate-700 hover:bg-slate-100'
          }`}
        >
          {yuborilmoqda === 'rad_etish' ? 'Yuborilmoqda…' : '✕ Rad etish'}
        </button>
        {xato && <p className="w-full text-sm text-qizil">{xato}</p>}
      </footer>
    </article>
  )
}

/** Manba havola bo'lsa (domen bilan boshlansa), bosiladigan qilamiz. */
function Manba({ manba }: { manba: string }) {
  const havola = /^https?:\/\//.test(manba) ? manba : /^[\w-]+(\.[\w-]+)+\//.test(manba) ? `https://${manba}` : null
  if (!havola) return <span>{manba}</span>
  return (
    <a href={havola} target="_blank" rel="noreferrer noopener" className="underline hover:text-slate-800">
      {manba}
    </a>
  )
}
