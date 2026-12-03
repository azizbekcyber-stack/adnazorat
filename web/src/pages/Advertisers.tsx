// Reklama beruvchilar (TARMOQ=1): jadval, reklama beruvchi <-> bloger grafi (kutubxonasiz SVG), qo'lda birlashtirish.
import { onReconnect } from '../lib/connection'
import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { Button, Card, EmptyState, ErrorBlock, Loading, PageHeader, SectionTitle, Stat } from '../components/ui'
import { relativeTime, shortNumber } from '../lib/format'
import { NetworkGraph } from '../components/NetworkGraph'
import { getNetwork, mergeAdvertisers, rejectAdvertiser, type Network } from '../lib/network'

export function AdvertisersPage() {
  const [net, setNet] = useState<Network | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [tick, setTick] = useState(0)
  const [sp] = useSearchParams()
  const focus = sp.get('tanlov')

  useEffect(() => onReconnect(() => setTick((t) => t + 1)), []) // server qaytdi: yangilanadi

  useEffect(() => {
    let alive = true
    getNetwork()
      .then((n) => {
        if (!alive) return
        setNet(n)
        setError(null)
      })
      .catch((e) => alive && !(net && /aloqa yo'q/.test(String(e))) && setError(e instanceof Error ? e.message : String(e)))
    return () => {
      alive = false
    }
  }, [tick]) // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="space-y-6">
      <PageHeader
        title="Reklama beruvchilar"
        description="Qaysi brend qaysi bloger va kanallar orqali reklama qilmoqda: postlar, belgisiz postlar, ochiq ishlar va qamrov."
      />
      {error && <ErrorBlock>{error}</ErrorBlock>}
      {!net && !error && <Loading />}
      {net && net.beruvchilar.length === 0 && (
        <EmptyState title="Reklama beruvchi hali aniqlanmagan">Tahlil qilingan reklama postlari paydo bo'lgach shu yerda ko'rinadi.</EmptyState>
      )}
      {net && net.beruvchilar.length > 0 && (
        <>
          <Totals net={net} />
          <AdvertiserTable net={net} />
          <NetworkGraph net={net} focus={focus} />
          <MergeForm net={net} onDone={() => setTick((t) => t + 1)} />
          <Rejected net={net} onDone={() => setTick((t) => t + 1)} />
        </>
      )}
    </div>
  )
}

/** Tarmoq bo'yicha jami: har post bir marta sanaladi (bitta post ikki reklama beruvchiga bog'lansa ham). */
function Totals({ net }: { net: Network }) {
  const j = net.jami
  return (
    <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
      <Stat label="Reklama beruvchilar" value={j.beruvchilar} note={`${j.manbalar} ta manba`} />
      <Stat label="Postlar" value={j.postlar} note={`${j.belgisiz} tasi belgisiz`} />
      <Stat label="Ochiq ishlar" value={j.ochiq_qizil + j.ochiq_sariq + j.binafsha} note={`${j.ochiq_qizil} QIZIL · ${j.ochiq_sariq} SARIQ · ${j.binafsha} ehtimol`} />
      <Stat label="Tasdiqlangan" value={j.tasdiqlangan} />
      <Stat label="Jami qamrov" value={j.qamrov ? shortNumber(j.qamrov) : '—'} note="har post bir marta" />
    </div>
  )
}

function Rejected({ net, onDone }: { net: Network; onDone: () => void }) {
  const [error, setError] = useState<string | null>(null)
  if (net.rad_etilganlar.length === 0) return null
  async function restore(id: string) {
    setError(null)
    try {
      await rejectAdvertiser(id, false)
      onDone()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    }
  }
  return (
    <Card>
      <SectionTitle>Reklama beruvchi emas deb belgilanganlar</SectionTitle>
      <ul className="mt-2 divide-y divide-slate-100 text-sm">
        {net.rad_etilganlar.map((r) => (
          <li key={r.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2">
            <span className="font-medium text-slate-700">{r.kalitlar.join(', ')}</span>
            <span className="text-xs text-slate-400">
              {r.kim ?? ''}
              {r.vaqt ? ` · ${relativeTime(r.vaqt)}` : ''}
            </span>
            <button type="button" onClick={() => restore(r.id)} className="ml-auto text-xs font-medium text-brand hover:underline">
              Qayta tiklash
            </button>
          </li>
        ))}
      </ul>
      {error && <p className="mt-2 text-sm text-qizil">{error}</p>}
    </Card>
  )
}

function AdvertiserTable({ net }: { net: Network }) {
  return (
    <Card className="p-0! sm:p-0!">
      <div className="overflow-x-auto">
        <table className="w-full min-w-[760px] text-sm">
          <thead className="bg-slate-50 text-xs text-slate-500 uppercase">
            <tr>
              <th className="px-4 py-2 text-left font-semibold">Reklama beruvchi</th>
              <th className="px-2 py-2 text-right font-semibold">Blogerlar</th>
              <th className="px-2 py-2 text-right font-semibold">Postlar</th>
              <th className="px-2 py-2 text-right font-semibold">Belgisiz</th>
              <th className="px-2 py-2 text-right font-semibold" title="Ochiq QIZIL / SARIQ / yashirin reklama ehtimoli">
                Ochiq ishlar
              </th>
              <th className="px-2 py-2 text-right font-semibold">Tasdiqlangan</th>
              <th className="px-4 py-2 text-right font-semibold">Jami qamrov</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {net.beruvchilar.map((r) => (
              <tr key={r.id} className="hover:bg-slate-50">
                <td className="px-4 py-2">
                  <Link to={`/beruvchi/${encodeURIComponent(r.id)}`} className="font-semibold text-slate-900 hover:text-brand hover:underline">
                    {r.nomi}
                  </Link>
                  {r.aliaslar.length > 1 && (
                    <div className="truncate text-xs text-slate-400" title={r.aliaslar.map((a) => a.nom).join(', ')}>
                      {r.aliaslar.length} ta nom: {r.aliaslar.map((a) => a.nom).join(', ')}
                    </div>
                  )}
                </td>
                <td className="px-2 py-2 text-right tabular-nums">{r.blogerlar}</td>
                <td className="px-2 py-2 text-right tabular-nums">{r.postlar}</td>
                <td className="px-2 py-2 text-right tabular-nums">{r.belgisiz_foiz === null ? '—' : `${r.belgisiz_foiz}%`}</td>
                <td className="px-2 py-2 text-right whitespace-nowrap tabular-nums">
                  <Count n={r.ochiq_qizil} className="text-qizil" />
                  <span className="text-slate-300"> / </span>
                  <Count n={r.ochiq_sariq} className="text-sariq" />
                  <span className="text-slate-300"> / </span>
                  <Count n={r.binafsha} className="text-purple-700" />
                </td>
                <td className="px-2 py-2 text-right tabular-nums">{r.tasdiqlangan}</td>
                <td className="px-4 py-2 text-right tabular-nums">{r.qamrov ? shortNumber(r.qamrov) : '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  )
}

function Count({ n, className }: { n: number; className: string }) {
  return <span className={n > 0 ? `font-semibold ${className}` : 'text-slate-400'}>{n}</span>
}

function MergeForm({ net, onDone }: { net: Network; onDone: () => void }) {
  const [from, setFrom] = useState('')
  const [into, setInto] = useState('')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const opts = [...net.beruvchilar].sort((a, b) => a.nomi.localeCompare(b.nomi))

  async function submit() {
    setBusy(true)
    setError(null)
    setMsg(null)
    try {
      await mergeAdvertisers(from, into)
      setMsg('Birlashtirildi (audit logga yozildi).')
      setFrom('')
      onDone()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card>
      <SectionTitle>Qo'lda birlashtirish</SectionTitle>
      <p className="mt-1 text-sm text-slate-500">
        Tizim bir xil brendni ikki xil yozuvda tanimagan bo'lsa, ularni birlashtiring. Ajratish reklama beruvchi sahifasida.
      </p>
      <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
        <select aria-label="Birlashtiriladigan" value={from} onChange={(e) => setFrom(e.target.value)} className="rounded-lg border border-slate-300 px-2 py-1.5">
          <option value="">— qaysi biri —</option>
          {opts.map((b) => (
            <option key={b.id} value={b.id}>
              {b.nomi}
            </option>
          ))}
        </select>
        <span className="text-slate-500">ni</span>
        <select aria-label="Qaysi biriga" value={into} onChange={(e) => setInto(e.target.value)} className="rounded-lg border border-slate-300 px-2 py-1.5">
          <option value="">— qaysi biriga —</option>
          {opts
            .filter((b) => b.id !== from)
            .map((b) => (
              <option key={b.id} value={b.id}>
                {b.nomi}
              </option>
            ))}
        </select>
        <Button variant="ikkinchi" onClick={submit} loading={busy} disabled={!from || !into || from === into}>
          Birlashtirish
        </Button>
        {msg && <span className="text-yashil">{msg}</span>}
        {error && <span className="text-qizil">{error}</span>}
      </div>
    </Card>
  )
}


