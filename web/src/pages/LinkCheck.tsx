// Havola tekshiruvi (kanal yoki akkauntning oxirgi N posti): jarayon jonli ("7/10: video yuklanmoqda…"), keyin natija:
// sarlavha, sanoqlar, ro'yxat (QIZIL, SARIQ, noaniq, oddiy), har qatordan tafsilot sahifasiga o'tish,
// "Kuzatuvga qo'shish" (manba API) va umumiy PDF. Manba kuzatuvga avtomatik qo'shilmaydi.
import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router'
import { Button, Card, ErrorBlock, Loading } from '../components/ui'
import { RowStatus, SourceResult } from '../components/SourceResult'
import { relativeTime } from '../lib/format'
import { getLinkCheck, LINK_KIND, linkCheckPdf, type LinkCheck } from '../lib/linkCheck'
import { addSource, PLATFORM } from '../lib/monitoring'
import { BulkView } from '../components/BulkView'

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
      <SourceResult
        platform={c.platforma}
        title={c.manba}
        subtitle={
          <>
            Havola tekshiruvi · {c.platforma && PLATFORM[c.platforma]} · {c.havola_turi ? LINK_KIND[c.havola_turi] : ''}
            {c.manba_turi && ` (${c.manba_turi})`} · oxirgi {c.n} ta post
            {c.tugagan && ` · ${relativeTime(c.tugagan)}`}
            {c.vaqt_s !== undefined && ` · ${Math.round(c.vaqt_s)} s`}
          </>
        }
        actions={
          <a href={linkCheckPdf(c.id)} className="rounded-lg border border-slate-300 bg-white px-4 py-2.5 text-sm font-semibold hover:bg-slate-50">
            PDF yuklab olish
          </a>
        }
        counts={s}
        rows={c.postlar ?? []}
      />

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
