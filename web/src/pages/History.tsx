// Tahlillar tarixi: oldingi tekshiruvlar jadvali, filtrlar bilan. Qator bosilsa Natija ekrani ochiladi.
import { onReconnect } from '../lib/connection'
import { useEffect, useState, type ReactNode } from 'react'
import { Link, useNavigate } from 'react-router'
import { SeverityBadge } from '../components/SeverityBadge'
import { EmptyState, Card, INPUT, Button, ErrorBlock, Loading } from '../components/ui'
import { getMeta, getHistory, type HistoryFilter } from '../lib/api'
import { INPUT_KIND, DECISION_STATUS, time } from '../lib/format'
import type { Meta } from '../lib/metaFallback'
import type { HistoryRow } from '../lib/types'
import { LINK_KIND, listLinkChecks, type LinkCheckSummary } from '../lib/linkCheck'
import { modeLabel } from '../lib/bulkCheck'
import { relativeTime } from '../lib/format'

const LIMIT = 25

const STATUS_CLASS: Record<string, string> = {
  korilmagan: 'bg-slate-100 text-slate-600',
  tasdiqlangan: 'bg-slate-900 text-white',
  rad_etilgan: 'bg-slate-200 text-slate-600',
}

export function HistoryPage() {
  const navigate = useNavigate()
  const [f, setF] = useState<HistoryFilter>({})
  const [rows, setRows] = useState<HistoryRow[] | null>(null)
  const [total, setTotal] = useState<number | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loadingMore, setLoadingMore] = useState(false)
  const [meta, setMeta] = useState<Meta | null>(null)

  useEffect(() => {
    getMeta().then(setMeta)
  }, [])

  const [tick, setTick] = useState(0)
  useEffect(() => onReconnect(() => setTick((t) => t + 1)), []) // server qaytdi: yangilanadi

  useEffect(() => {
    let cancelled = false
    getHistory(f, LIMIT, 0)
      .then((r) => {
        if (cancelled) return
        setRows(r.qatorlar)
        setTotal(r.jami)
        setError(null)
      })
      .catch((e) => !cancelled && !(rows && /aloqa yo'q/.test(String(e))) && setError(e instanceof Error ? e.message : String(e)))
    return () => {
      cancelled = true
    }
  }, [f, tick]) // eslint-disable-line react-hooks/exhaustive-deps

  async function loadMore() {
    if (!rows) return
    setLoadingMore(true)
    try {
      const r = await getHistory(f, LIMIT, rows.length)
      setRows([...rows, ...r.qatorlar])
      setTotal(r.jami)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setLoadingMore(false)
    }
  }

  const change = (k: keyof HistoryFilter, v: string) => {
    setRows(null)
    setF({ ...f, [k]: v || undefined })
  }
  const hasFilter = Object.values(f).some(Boolean)
  const category = (id: string) => meta?.kategoriyalar.find((k) => k.id === id)?.nomi ?? id
  const done = rows !== null && (total !== null ? rows.length >= total : rows.length % LIMIT !== 0)

  return (
    <div className="space-y-5">
      <LinkChecks />
      {/* Filtrlar */}
      <Card className="p-4! sm:p-4!">
        <div className="flex flex-wrap items-end gap-3">
          <div className="flex rounded-lg border border-slate-300 p-0.5" role="group" aria-label="Daraja">
            {['', 'QIZIL', 'SARIQ', 'YASHIL'].map((d) => (
              <button
                key={d || 'hammasi'}
                type="button"
                onClick={() => change('daraja', d)}
                className={`rounded-md px-3 py-1.5 text-sm font-medium ${
                  (f.daraja ?? '') === d ? 'bg-slate-900 text-white' : 'text-slate-600 hover:bg-slate-100'
                }`}
              >
                {d || 'Hammasi'}
              </button>
            ))}
          </div>
          <FilterField label="Kirish turi">
            <select value={f.kirish_turi ?? ''} onChange={(e) => change('kirish_turi', e.target.value)} className={INPUT}>
              <option value="">Hammasi</option>
              {Object.entries(INPUT_KIND).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
          </FilterField>
          <FilterField label="Inspektor qarori">
            <select value={f.qaror ?? ''} onChange={(e) => change('qaror', e.target.value)} className={INPUT}>
              <option value="">Hammasi</option>
              {Object.entries(DECISION_STATUS).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
          </FilterField>
          <FilterField label="Sanadan">
            <input type="date" value={f.dan ?? ''} onChange={(e) => change('dan', e.target.value)} className={INPUT} />
          </FilterField>
          <FilterField label="Sanagacha">
            <input type="date" value={f.gacha ?? ''} onChange={(e) => change('gacha', e.target.value)} className={INPUT} />
          </FilterField>
          {hasFilter && (
            <Button variant="oddiy" onClick={() => (setRows(null), setF({}))}>
              Tozalash
            </Button>
          )}
          <div className="ml-auto flex items-center gap-4">
            <Link to="/benchmark" className="text-sm font-medium whitespace-nowrap text-brand hover:underline">
              Benchmark (tizim aniqligi)
            </Link>
            <Link
              to="/tekshirish"
              className="rounded-lg bg-brand px-4 py-2.5 text-sm font-semibold whitespace-nowrap text-white hover:bg-brand-hover"
            >
              + Yangi tekshiruv
            </Link>
          </div>
        </div>
      </Card>

      {error && <ErrorBlock>{error}</ErrorBlock>}

      {rows === null && !error && <Loading />}

      {rows !== null && rows.length === 0 && (
        <EmptyState title={hasFilter ? "Filtrga mos tekshiruv yo'q" : "Hali tekshiruv yo'q"}>
          {hasFilter ? (
            "Filtrlarni o'zgartirib ko'ring."
          ) : (
            <Link to="/tekshirish" className="text-brand hover:underline">
              Birinchi reklamani tekshiring
            </Link>
          )}
        </EmptyState>
      )}

      {rows !== null && rows.length > 0 && (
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
              {rows.map((q) => (
                <tr
                  key={q.id}
                  onClick={() => navigate(`/natija/${q.id}`)}
                  className="cursor-pointer align-top transition hover:bg-slate-50"
                >
                  <td className="px-4 py-3">
                    <SeverityBadge severity={q.daraja} />
                  </td>
                  <td className="max-w-md px-4 py-3">
                    <Link to={`/natija/${q.id}`} className="line-clamp-2 text-slate-800" onClick={(e) => e.stopPropagation()}>
                      {q.matn || <span className="text-slate-400">matn yo'q</span>}
                    </Link>
                    <span className="mt-0.5 block text-xs text-slate-500">
                      {INPUT_KIND[q.kirish_turi] ?? q.kirish_turi}
                      {q.kanal && ` · ${q.kanal}`}
                    </span>
                  </td>
                  <td className="px-4 py-3 text-slate-600">{category(q.kategoriya)}</td>
                  <td className="px-4 py-3 text-center font-semibold tabular-nums">{q.topilmalar}</td>
                  <td className="px-4 py-3">
                    <span className={`rounded-md px-2 py-0.5 text-xs font-semibold whitespace-nowrap ${STATUS_CLASS[q.holat]}`}>
                      {DECISION_STATUS[q.holat]}
                    </span>
                  </td>
                  <td className="px-4 py-3 whitespace-nowrap text-slate-500">{time(q.yaratilgan)}</td>
                </tr>
              ))}
            </tbody>
          </table>

          {/* Kichik ekran: ro'yxat */}
          <ul className="divide-y divide-slate-100 md:hidden">
            {rows.map((q) => (
              <li key={q.id}>
                <Link to={`/natija/${q.id}`} className="block space-y-1.5 px-4 py-3 hover:bg-slate-50">
                  <div className="flex items-center justify-between gap-2">
                    <SeverityBadge severity={q.daraja} />
                    <span className="text-xs text-slate-500">{time(q.yaratilgan)}</span>
                  </div>
                  <p className="line-clamp-2 text-sm text-slate-800">{q.matn}</p>
                  <div className="flex flex-wrap gap-x-3 text-xs text-slate-500">
                    <span>{INPUT_KIND[q.kirish_turi] ?? q.kirish_turi}</span>
                    <span>{q.topilmalar} topilma</span>
                    <span>{DECISION_STATUS[q.holat]}</span>
                  </div>
                </Link>
              </li>
            ))}
          </ul>

          <div className="flex items-center justify-between gap-3 border-t border-slate-200 px-4 py-3 text-sm text-slate-500">
            <span>
              {rows.length}
              {total !== null && ` / ${total}`} ta
            </span>
            {!done && (
              <Button variant="ikkinchi" loading={loadingMore} onClick={loadMore}>
                Ko'proq ko'rsatish
              </Button>
            )}
          </div>
        </Card>
      )}
    </div>
  )
}

function FilterField({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="block min-w-36">
      <span className="mb-1 block text-xs font-medium text-slate-500">{label}</span>
      {children}
    </label>
  )
}

/** Havola tekshiruvlari (kanal yoki akkauntning oxirgi N posti): har biri alohida "Tekshiruv" yozuvi. */
function LinkChecks() {
  const [rows, setRows] = useState<LinkCheckSummary[]>([])
  useEffect(() => {
    let cancelled = false
    listLinkChecks().then((r) => !cancelled && setRows(r))
    return () => {
      cancelled = true
    }
  }, [])
  if (rows.length === 0) return null
  return (
    <Card className="p-0! sm:p-0!">
      <div className="border-b border-slate-100 px-5 py-3 text-xs font-semibold tracking-wide text-slate-500 uppercase">
        Havola tekshiruvlari
      </div>
      <ul className="divide-y divide-slate-100">
        {rows.map((r) => (
          <li key={r.id}>
            <Link to={`/tekshiruv/${r.id}`} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-5 py-3 text-sm hover:bg-slate-50">
              {r.tur === 'ommaviy_tekshiruv' ? (
                <>
                  <span className="font-semibold text-slate-900">Ommaviy tekshiruv #{r.id}</span>
                  <span className="text-slate-500">
                    {r.manbalar_soni} ta manba ({(r.manbalar_nomi ?? []).join(', ')}) · {modeLabel(r.rejim)}
                  </span>
                </>
              ) : (
                <>
                  <span className="font-semibold text-slate-900">{r.manba}</span>
                  <span className="text-slate-500">
                    {r.havola_turi ? LINK_KIND[r.havola_turi] : ''} · oxirgi {r.n} ta
                  </span>
                </>
              )}
              {r.sanoqlar && (
                <span className="text-slate-600">
                  {r.sanoqlar.tekshirildi} tekshirildi · {r.sanoqlar.reklama} reklama
                  {r.sanoqlar.QIZIL > 0 && <span className="font-semibold text-qizil"> · {r.sanoqlar.QIZIL} QIZIL</span>}
                  {r.sanoqlar.SARIQ > 0 && <span className="font-semibold text-sariq"> · {r.sanoqlar.SARIQ} SARIQ</span>}
                </span>
              )}
              <span className="ml-auto text-xs text-slate-400">{r.tugagan ? relativeTime(r.tugagan) : ''}</span>
            </Link>
          </li>
        ))}
      </ul>
    </Card>
  )
}
