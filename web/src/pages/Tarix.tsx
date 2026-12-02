// Tahlillar tarixi: oldingi tekshiruvlar jadvali, filtrlar bilan. Qator bosilsa Natija ekrani ochiladi.
import { useEffect, useState, type ReactNode } from 'react'
import { Link, useNavigate } from 'react-router'
import { DarajaBelgi } from '../components/DarajaBelgi'
import { BoshHolat, Card, INPUT, SahifaSarlavha, Tugma, XatoBlok, Yuklanmoqda } from '../components/ui'
import { metaOl, tarixOl, type TarixFiltr } from '../lib/api'
import { KIRISH_TURI, QAROR_HOLATI, vaqt } from '../lib/format'
import type { Meta } from '../lib/mock'
import type { TarixQator } from '../lib/types'

const LIMIT = 25

const HOLAT_KLASS: Record<string, string> = {
  korilmagan: 'bg-slate-100 text-slate-600',
  tasdiqlangan: 'bg-slate-900 text-white',
  rad_etilgan: 'bg-slate-200 text-slate-600',
}

export function Tarix() {
  const navigate = useNavigate()
  const [f, setF] = useState<TarixFiltr>({})
  const [qatorlar, setQatorlar] = useState<TarixQator[] | null>(null)
  const [jami, setJami] = useState<number | null>(null)
  const [manba, setManba] = useState<'server' | 'brauzer'>('server')
  const [xato, setXato] = useState<string | null>(null)
  const [yana, setYana] = useState(false)
  const [meta, setMeta] = useState<Meta | null>(null)

  useEffect(() => {
    metaOl().then(setMeta)
  }, [])

  useEffect(() => {
    let bekor = false
    tarixOl(f, LIMIT, 0)
      .then((r) => {
        if (bekor) return
        setQatorlar(r.qatorlar)
        setJami(r.jami)
        setManba(r.manba)
        setXato(null)
      })
      .catch((e) => !bekor && setXato(e instanceof Error ? e.message : String(e)))
    return () => {
      bekor = true
    }
  }, [f])

  async function koproq() {
    if (!qatorlar) return
    setYana(true)
    try {
      const r = await tarixOl(f, LIMIT, qatorlar.length)
      setQatorlar([...qatorlar, ...r.qatorlar])
      setJami(r.jami)
    } catch (e) {
      setXato(e instanceof Error ? e.message : String(e))
    } finally {
      setYana(false)
    }
  }

  const ozgar = (k: keyof TarixFiltr, v: string) => {
    setQatorlar(null)
    setF({ ...f, [k]: v || undefined })
  }
  const filtrBor = Object.values(f).some(Boolean)
  const kategoriya = (id: string) => meta?.kategoriyalar.find((k) => k.id === id)?.nomi ?? id
  const tugadi = qatorlar !== null && (jami !== null ? qatorlar.length >= jami : qatorlar.length % LIMIT !== 0)

  return (
    <div className="space-y-5">
      <SahifaSarlavha
        title="Tahlillar tarixi"
        tavsif={
          manba === 'brauzer'
            ? 'Shu brauzerda qilingan tekshiruvlar.'
            : 'Barcha tekshiruvlar, eng yangisi birinchi.'
        }
      >
        <Link to="/" className="rounded-lg bg-brand px-4 py-2.5 text-sm font-semibold text-white hover:bg-brand-hover">
          + Yangi tekshiruv
        </Link>
      </SahifaSarlavha>

      {/* Filtrlar */}
      <Card className="p-4! sm:p-4!">
        <div className="flex flex-wrap items-end gap-3">
          <div className="flex rounded-lg border border-slate-300 p-0.5" role="group" aria-label="Daraja">
            {['', 'QIZIL', 'SARIQ', 'YASHIL'].map((d) => (
              <button
                key={d || 'hammasi'}
                type="button"
                onClick={() => ozgar('daraja', d)}
                className={`rounded-md px-3 py-1.5 text-sm font-medium ${
                  (f.daraja ?? '') === d ? 'bg-slate-900 text-white' : 'text-slate-600 hover:bg-slate-100'
                }`}
              >
                {d || 'Hammasi'}
              </button>
            ))}
          </div>
          <Filtr label="Kirish turi">
            <select value={f.kirish_turi ?? ''} onChange={(e) => ozgar('kirish_turi', e.target.value)} className={INPUT}>
              <option value="">Hammasi</option>
              {Object.entries(KIRISH_TURI).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
          </Filtr>
          <Filtr label="Inspektor qarori">
            <select value={f.qaror ?? ''} onChange={(e) => ozgar('qaror', e.target.value)} className={INPUT}>
              <option value="">Hammasi</option>
              {Object.entries(QAROR_HOLATI).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
          </Filtr>
          <Filtr label="Sanadan">
            <input type="date" value={f.dan ?? ''} onChange={(e) => ozgar('dan', e.target.value)} className={INPUT} />
          </Filtr>
          <Filtr label="Sanagacha">
            <input type="date" value={f.gacha ?? ''} onChange={(e) => ozgar('gacha', e.target.value)} className={INPUT} />
          </Filtr>
          {filtrBor && (
            <Tugma tur="oddiy" onClick={() => (setQatorlar(null), setF({}))}>
              Tozalash
            </Tugma>
          )}
        </div>
      </Card>

      {xato && <XatoBlok>{xato}</XatoBlok>}

      {qatorlar === null && !xato && <Yuklanmoqda />}

      {qatorlar !== null && qatorlar.length === 0 && (
        <BoshHolat title={filtrBor ? "Filtrga mos tekshiruv yo'q" : "Hali tekshiruv yo'q"}>
          {filtrBor ? (
            "Filtrlarni o'zgartirib ko'ring."
          ) : (
            <Link to="/" className="text-brand hover:underline">
              Birinchi reklamani tekshiring
            </Link>
          )}
        </BoshHolat>
      )}

      {qatorlar !== null && qatorlar.length > 0 && (
        <Card className="overflow-hidden p-0! sm:p-0!">
          {/* Katta ekran: jadval */}
          <table className="hidden w-full text-sm md:table">
            <thead className="border-b border-slate-200 bg-slate-50 text-left text-xs font-semibold tracking-wide text-slate-500 uppercase">
              <tr>
                <th className="px-4 py-3">Daraja</th>
                <th className="px-4 py-3">Reklama</th>
                <th className="px-4 py-3">Kategoriya</th>
                <th className="px-4 py-3 text-center">Topilma</th>
                <th className="px-4 py-3">Qaror</th>
                <th className="px-4 py-3">Sana</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {qatorlar.map((q) => (
                <tr
                  key={q.id}
                  onClick={() => navigate(`/natija/${q.id}`)}
                  className="cursor-pointer align-top transition hover:bg-slate-50"
                >
                  <td className="px-4 py-3">
                    <DarajaBelgi daraja={q.daraja} />
                  </td>
                  <td className="max-w-md px-4 py-3">
                    <Link to={`/natija/${q.id}`} className="line-clamp-2 text-slate-800" onClick={(e) => e.stopPropagation()}>
                      {q.matn || <span className="text-slate-400">matn yo'q</span>}
                    </Link>
                    <span className="mt-0.5 block text-xs text-slate-500">
                      {KIRISH_TURI[q.kirish_turi] ?? q.kirish_turi}
                      {q.kanal && ` · ${q.kanal}`}
                    </span>
                  </td>
                  <td className="px-4 py-3 text-slate-600">{kategoriya(q.kategoriya)}</td>
                  <td className="px-4 py-3 text-center font-semibold tabular-nums">{q.topilmalar}</td>
                  <td className="px-4 py-3">
                    <span className={`rounded-md px-2 py-0.5 text-xs font-semibold whitespace-nowrap ${HOLAT_KLASS[q.holat]}`}>
                      {QAROR_HOLATI[q.holat]}
                    </span>
                  </td>
                  <td className="px-4 py-3 whitespace-nowrap text-slate-500">{vaqt(q.yaratilgan)}</td>
                </tr>
              ))}
            </tbody>
          </table>

          {/* Kichik ekran: ro'yxat */}
          <ul className="divide-y divide-slate-100 md:hidden">
            {qatorlar.map((q) => (
              <li key={q.id}>
                <Link to={`/natija/${q.id}`} className="block space-y-1.5 px-4 py-3 hover:bg-slate-50">
                  <div className="flex items-center justify-between gap-2">
                    <DarajaBelgi daraja={q.daraja} />
                    <span className="text-xs text-slate-500">{vaqt(q.yaratilgan)}</span>
                  </div>
                  <p className="line-clamp-2 text-sm text-slate-800">{q.matn}</p>
                  <div className="flex flex-wrap gap-x-3 text-xs text-slate-500">
                    <span>{KIRISH_TURI[q.kirish_turi] ?? q.kirish_turi}</span>
                    <span>{q.topilmalar} topilma</span>
                    <span>{QAROR_HOLATI[q.holat]}</span>
                  </div>
                </Link>
              </li>
            ))}
          </ul>

          <div className="flex items-center justify-between gap-3 border-t border-slate-200 px-4 py-3 text-sm text-slate-500">
            <span>
              {qatorlar.length}
              {jami !== null && ` / ${jami}`} ta
            </span>
            {!tugadi && (
              <Tugma tur="ikkinchi" yuklanmoqda={yana} onClick={koproq}>
                Ko'proq ko'rsatish
              </Tugma>
            )}
          </div>
        </Card>
      )}
    </div>
  )
}

function Filtr({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="block min-w-36">
      <span className="mb-1 block text-xs font-medium text-slate-500">{label}</span>
      {children}
    </label>
  )
}
