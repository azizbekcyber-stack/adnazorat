// Havola tekshiruvi (kanal yoki akkauntning oxirgi N posti): jarayon jonli ("7/10: video yuklanmoqda…"), keyin natija:
// sarlavha, sanoqlar, ro'yxat (QIZIL, SARIQ, noaniq, oddiy), har qatordan tafsilot sahifasiga o'tish,
// "Kuzatuvga qo'shish" (manba API) va umumiy PDF. Manba kuzatuvga avtomatik qo'shilmaydi.
import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router'
import { PlatformIcon } from '../components/Platform'
import { SeverityBadge } from '../components/SeverityBadge'
import { Button, Card, ErrorBlock, Loading, SectionTitle, Stat } from '../components/ui'
import { relativeTime } from '../lib/format'
import { getLinkCheck, LINK_KIND, linkCheckPdf, type LinkCheck, type LinkCheckRow } from '../lib/linkCheck'
import { maskNumbers } from '../lib/mask'
import { addSource, PLATFORM } from '../lib/monitoring'
import { BulkView } from '../components/BulkView'

const KIND_LABEL: Record<string, string> = { reklama: 'Reklama', noaniq: 'Noaniq', oddiy: 'Oddiy post' }
const KIND_CLASS: Record<string, string> = {
  reklama: 'bg-brand-bg text-brand ring-brand/30',
  noaniq: 'bg-amber-50 text-amber-800 ring-amber-300',
  oddiy: 'bg-slate-100 text-slate-600 ring-slate-300',
}

export function LinkCheckPage() {
  const { id = '' } = useParams()
  return <LinkCheckView key={id} id={id} />
}

function LinkCheckView({ id }: { id: string }) {
  const [c, setC] = useState<LinkCheck | null>(null)
  const [error, setError] = useState<string | null>(null)
  const running = c !== null && (c.holat === 'kutilmoqda' || c.holat === 'ishlamoqda')

  useEffect(() => {
    let cancelled = false
    let t: ReturnType<typeof setInterval> | undefined
    const load = () =>
      getLinkCheck(id)
        .then((r) => {
          if (cancelled) return
          setC(r)
          if (r.holat === 'tayyor' || r.holat === 'xato') clearInterval(t) // tugadi: boshqa so'ramaymiz
        })
        .catch((e) => !cancelled && setError(e instanceof Error ? e.message : String(e)))
    load()
    t = setInterval(load, 2000)
    return () => {
      cancelled = true
      clearInterval(t)
    }
  }, [id])

  if (error) return <ErrorBlock title="Tekshiruv ochilmadi">{error}</ErrorBlock>
  if (!c) return <Loading />

  return (
    <div className="space-y-5">
      <Link to="/tekshirish" className="inline-flex items-center gap-1 text-sm font-medium text-slate-600 hover:text-slate-900">
        ← Tekshirish
      </Link>
      {c.tur === 'ommaviy' || c.tur === 'ommaviy_tekshiruv' ? (
        <BulkView c={c} />
      ) : c.holat === 'xato' ? (
        <Card className="space-y-3">
          <h1 className="text-xl font-bold">Havolani tekshirib bo'lmadi</h1>
          <p className="text-sm text-slate-500 break-all">{c.havola}</p>
          <ErrorBlock title="Sabab">{c.xato}</ErrorBlock>
          <Link to="/tekshirish" className="inline-block text-sm font-semibold text-brand hover:underline">
            Tekshirish sahifasiga qaytish (Video bo'limi orqali yuklash mumkin) →
          </Link>
        </Card>
      ) : running ? (
        <Progress c={c} />
      ) : (
        <Result c={c} />
      )}
    </div>
  )
}

function Progress({ c }: { c: LinkCheck }) {
  const total = c.jarayon?.jami ?? 0
  const done = c.jarayon?.tayyor ?? 0
  return (
    <Card className="space-y-4">
      <div>
        <h1 className="text-xl font-bold">Postlar tekshirilmoqda</h1>
        <p className="mt-1 text-sm break-all text-slate-500">{c.havola}</p>
      </div>
      <div>
        <div className="mb-1 flex justify-between text-sm">
          <span className="font-medium text-slate-800">{c.bosqich ?? 'boshlanmoqda…'}</span>
          {total > 0 && (
            <span className="text-slate-500 tabular-nums">
              {done}/{total}
            </span>
          )}
        </div>
        <div className="h-2 rounded-full bg-slate-100">
          <div className="h-2 rounded-full bg-brand transition-all" style={{ width: `${total ? Math.max(4, (done / total) * 100) : 4}%` }} />
        </div>
      </div>
      {!!c.postlar?.length && (
        <ul className="divide-y divide-slate-100 text-sm">
          {c.postlar.map((p) => (
            <li key={p.post_id} className="flex items-center gap-3 py-2">
              <span className="w-24 shrink-0 text-xs text-slate-500">{p.sana ? relativeTime(p.sana) : `#${p.post_id}`}</span>
              <span className="min-w-0 flex-1 truncate text-slate-700">{p.havola}</span>
              <RowStatus p={p} />
            </li>
          ))}
        </ul>
      )}
      <p className="text-xs text-slate-500">Bir vaqtda 2 ta post ishlanadi. Sahifani yopsangiz ham tekshiruv davom etadi: natija Tarix'da.</p>
    </Card>
  )
}

function RowStatus({ p }: { p: LinkCheckRow }) {
  if (p.holat === 'xato')
    return (
      <span className="shrink-0 rounded bg-qizil-bg px-2 py-0.5 text-xs font-semibold text-qizil" title={p.xato}>
        xato
      </span>
    )
  if (p.holat === 'tayyor') return <KindTag kind={p.tur} />
  return <span className="shrink-0 text-xs text-slate-400">{p.holat === 'ishlamoqda' ? 'ishlanmoqda…' : 'navbatda'}</span>
}

function KindTag({ kind }: { kind?: string }) {
  if (!kind) return null
  return <span className={`shrink-0 rounded-md px-2 py-0.5 text-xs font-semibold ring-1 ${KIND_CLASS[kind]}`}>{KIND_LABEL[kind]}</span>
}

function Result({ c }: { c: LinkCheck }) {
  const s = c.sanoqlar
  const [adding, setAdding] = useState(false)
  const [added, setAdded] = useState<string | null>(null)
  const [addError, setAddError] = useState<string | null>(null)

  async function add() {
    if (!c.platforma || !c.manba) return
    setAdding(true)
    setAddError(null)
    try {
      const r = await addSource({ platforma: c.platforma, username: c.manba })
      setAdded(`Kuzatuvga qo'shildi: ${r.manba.nomi}${r.ogohlantirish ? ` (${r.ogohlantirish})` : ''}`)
    } catch (e) {
      setAddError(e instanceof Error ? e.message : String(e))
    } finally {
      setAdding(false)
    }
  }

  return (
    <>
      <Card>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h1 className="flex items-center gap-2 text-xl font-bold">
              {c.platforma && <PlatformIcon platform={c.platforma} className="size-5 text-slate-500" />}
              {c.manba}
            </h1>
            <p className="mt-1 text-sm text-slate-500">
              {c.platforma && PLATFORM[c.platforma]} · {c.havola_turi ? LINK_KIND[c.havola_turi] : ''}
              {c.manba_turi && ` (${c.manba_turi})`} · oxirgi {c.n} ta post
              {c.tugagan && ` · ${relativeTime(c.tugagan)}`}
              {c.vaqt_s !== undefined && ` · ${Math.round(c.vaqt_s)} s`}
            </p>
          </div>
          <a href={linkCheckPdf(c.id)} className="rounded-lg border border-slate-300 bg-white px-4 py-2.5 text-sm font-semibold hover:bg-slate-50">
            PDF yuklab olish
          </a>
        </div>
      </Card>

      {s && (
        <div className="grid grid-cols-3 gap-3 sm:grid-cols-6">
          <Stat label="Tekshirildi" value={s.tekshirildi} note={s.xato ? `${s.xato} ta xato` : s.keshdan ? `${s.keshdan} ta keshdan` : undefined} />
          <Stat label="Reklama" value={s.reklama} />
          <Stat label="Noaniq" value={s.noaniq} />
          <Stat label="Oddiy" value={s.oddiy} />
          <Stat label="QIZIL" value={s.QIZIL} emphasis={s.QIZIL ? 'border-qizil/50 bg-qizil-bg' : undefined} />
          <Stat label="SARIQ" value={s.SARIQ} emphasis={s.SARIQ ? 'border-sariq/50 bg-sariq-bg' : undefined} />
        </div>
      )}

      <Card className="p-0! sm:p-0!">
        <div className="border-b border-slate-100 px-5 py-4">
          <SectionTitle>Postlar: avval QIZIL, keyin SARIQ, noaniq, oddiy</SectionTitle>
        </div>
        <ul className="divide-y divide-slate-100">
          {(c.postlar ?? []).map((p) => (
            <li key={p.post_id} className="flex flex-wrap items-start gap-3 px-5 py-3.5">
              <div className="flex w-28 shrink-0 flex-col items-start gap-1">
                {p.daraja && p.daraja !== 'YASHIL' ? <SeverityBadge severity={p.daraja} /> : <RowStatus p={p} />}
                {p.daraja && p.daraja !== 'YASHIL' && <KindTag kind={p.tur} />}
              </div>
              <div className="min-w-0 flex-1 basis-60 space-y-1 text-sm">
                <div className="font-medium text-slate-900">
                  {p.holat === 'xato' ? 'Post tekshirilmadi' : (p.sarlavha ?? (p.tur === 'oddiy' ? 'Reklama emas' : 'Qoida buzilishi belgisi topilmadi'))}
                </div>
                {(p.sabab || p.xato) && <p className="text-xs text-slate-500">{p.xato ?? p.sabab}</p>}
                {p.matn_boshi && <p className="line-clamp-2 text-xs text-slate-600">{maskNumbers(p.matn_boshi)}</p>}
                <div className="flex flex-wrap gap-x-3 text-xs text-slate-400">
                  {p.sana && <span>{relativeTime(p.sana)}</span>}
                  {p.keshdan && <span>avval tekshirilgan (keshdan)</span>}
                </div>
              </div>
              <div className="flex shrink-0 flex-col items-end gap-1 text-sm">
                {p.hisobot && (
                  <Link to={`/natija/${p.hisobot}`} className="font-semibold text-brand hover:underline">
                    Tafsilot →
                  </Link>
                )}
                {p.havola && (
                  <a href={p.havola} target="_blank" rel="noreferrer" className="text-xs text-slate-500 hover:text-brand hover:underline">
                    Asl post ↗
                  </a>
                )}
              </div>
            </li>
          ))}
        </ul>
      </Card>

      <Card className="flex flex-wrap items-center justify-between gap-3">
        <div className="text-sm text-slate-600">
          Bu manba kuzatuvga qo'shilmagan: tekshiruv bir martalik. Doimiy kuzatish uchun qo'shing.
          {added && <div className="mt-1 text-yashil">{added}</div>}
          {addError && <div className="mt-1 text-qizil">{addError}</div>}
        </div>
        <Button onClick={add} loading={adding} disabled={!!added}>
          Kuzatuvga qo'shish
        </Button>
      </Card>
    </>
  )
}
