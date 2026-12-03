// Reklama beruvchi profili (TARMOQ=1): blogerlar, kreativlar (KREATIV=1), barcha postlar, vaqt chizig'i, aliaslarni ajratish.
import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { Button, Card, ErrorBlock, Loading, PageHeader, SectionTitle, Stat } from '../components/ui'
import { localTime, relativeTime, shortNumber } from '../lib/format'
import {
  EDGE_COLOR,
  EDGE_LABEL,
  getAdvertiser,
  rejectAdvertiser,
  splitAdvertiser,
  sourcePageId,
  useFeatures,
  type AdvertiserProfile,
} from '../lib/network'

export function AdvertiserPage() {
  const { id = '' } = useParams()
  const [d, setD] = useState<AdvertiserProfile | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [tick, setTick] = useState(0)
  const features = useFeatures()
  const [sp] = useSearchParams()

  useEffect(() => {
    let alive = true
    getAdvertiser(id)
      .then((x) => alive && setD(x))
      .catch((e) => alive && setError(e instanceof Error ? e.message : String(e)))
    return () => {
      alive = false
    }
  }, [id, tick])

  // "Postlarni ko'rish" (graf paneli): ?bolim=postlar -> postlar ro'yxatiga
  useEffect(() => {
    if (d && sp.get('bolim') === 'postlar') document.getElementById('postlar')?.scrollIntoView({ block: 'start' })
  }, [d, sp])

  if (error) return <ErrorBlock>{error}</ErrorBlock>
  if (!d) return <Loading />
  const open = d.ochiq_qizil + d.ochiq_sariq + d.binafsha
  const maxMonth = Math.max(1, ...d.vaqt_chizigi.map((m) => m.postlar))

  return (
    <div className="space-y-6">
      <div>
        <Link to="/beruvchilar" className="text-sm text-slate-500 hover:text-brand hover:underline">
          ← Reklama beruvchilar
        </Link>
      </div>
      <PageHeader
        title={d.nomi}
        description={d.aliaslar.length > 1 ? `Nomlari: ${d.aliaslar.map((a) => `${a.nom} (${a.soni})`).join(', ')}` : undefined}
      />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        <Stat label="Blogerlar" value={d.blogerlar} note={`${d.manbalar} ta manba`} />
        <Stat label="Postlar" value={d.postlar} note={d.belgisiz_foiz === null ? undefined : `${d.belgisiz_foiz}% belgisiz`} />
        <Stat label="Ochiq ishlar" value={open} note={`${d.ochiq_qizil} QIZIL · ${d.ochiq_sariq} SARIQ · ${d.binafsha} ehtimol`} />
        <Stat label="Tasdiqlangan" value={d.tasdiqlangan} />
        <Stat label="Jami qamrov" value={d.qamrov ? shortNumber(d.qamrov) : '—'} />
      </div>

      <Card>
        <SectionTitle>Blogerlar va kanallar</SectionTitle>
        <ul className="mt-3 divide-y divide-slate-100 text-sm">
          {d.boglanishlar.map((e) => (
            <li key={e.manba} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2">
              <span className="inline-block size-2.5 rounded-full" style={{ background: EDGE_COLOR[e.holat] }} title={EDGE_LABEL[e.holat]} />
              <Link to={`/manba/${sourcePageId(e.manba)}`} className="font-medium hover:text-brand hover:underline">
                @{e.manba.split('/').slice(1).join('/')}
              </Link>
              <span className="rounded bg-slate-100 px-1.5 py-0.5 text-xs text-slate-600">{e.munosabat}</span>
              <span className="text-slate-500">
                {e.postlar} ta post · {e.belgisiz} tasi belgisiz
                {e.ochiq_qizil + e.ochiq_sariq + e.binafsha > 0 ? ` · ${e.ochiq_qizil + e.ochiq_sariq + e.binafsha} ochiq ish` : ''}
                {e.qamrov ? ` · ${shortNumber(e.qamrov)} qamrov` : ''}
                {e.oxirgi ? ` · ${relativeTime(e.oxirgi)}` : ''}
              </span>
            </li>
          ))}
        </ul>
      </Card>

      {features.kreativ && (
        <Card>
          <SectionTitle>Kreativlar</SectionTitle>
          {d.kreativlar.length === 0 ? (
            <p className="mt-2 text-sm text-slate-500">Bu reklama beruvchining kreativi hali hisoblanmagan.</p>
          ) : (
            <ul className="mt-3 divide-y divide-slate-100 text-sm">
              {d.kreativlar.map((k) => (
                <li key={k.id} className="flex flex-wrap items-center gap-x-3 py-2">
                  <Link to={`/kreativ/${encodeURIComponent(k.id)}`} className="font-mono font-medium hover:text-brand hover:underline">
                    {k.id}
                  </Link>
                  <span className="text-slate-500">
                    {k.soni} joylashuv · {k.manbalar} manba{k.jami_qamrov ? ` · ${shortNumber(k.jami_qamrov)} qamrov` : ''}
                    {k.oxirgi ? ` · oxirgi ${localTime(k.oxirgi)}` : ''}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </Card>
      )}

      {d.vaqt_chizigi.length > 0 && (
        <Card>
          <SectionTitle>Vaqt chizig'i (oylar bo'yicha postlar)</SectionTitle>
          <div className="mt-3 flex items-end gap-2" style={{ height: 96 }}>
            {d.vaqt_chizigi.map((m) => (
              <div key={m.oy} className="flex flex-1 flex-col items-center justify-end gap-1" style={{ maxWidth: 64 }}>
                <span className="text-xs tabular-nums text-slate-600">{m.postlar}</span>
                <div className="w-full rounded-t bg-brand" style={{ height: `${(m.postlar / maxMonth) * 60}px` }} />
                <span className="text-[11px] text-slate-500">{m.oy}</span>
              </div>
            ))}
          </div>
        </Card>
      )}

      <Card className="scroll-mt-24 p-0! sm:p-0!">
        <div id="postlar" className="scroll-mt-24 px-5 pt-5 sm:px-6">
          <SectionTitle>Barcha postlar ({d.postlar_royxati.length})</SectionTitle>
        </div>
        <ul className="mt-2 divide-y divide-slate-100 text-sm">
          {d.postlar_royxati.map((p) => (
            <li key={`${p.kanal}/${p.havola}`} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-5 py-2 sm:px-6">
              <span className="w-28 shrink-0 text-slate-500">{p.sana ? localTime(p.sana) : '—'}</span>
              <span className="font-medium">@{p.kanal}</span>
              {p.belgi_bor === false && <span className="rounded bg-qizil-bg px-1.5 py-0.5 text-xs text-qizil">belgisiz</span>}
              {p.belgi_bor === true && <span className="rounded bg-yashil-bg px-1.5 py-0.5 text-xs text-yashil">belgi bor</span>}
              {p.bildirishnoma ? (
                <Link to={`/kuzatuv/${p.bildirishnoma}`} className="text-brand hover:underline">
                  bildirishnoma
                </Link>
              ) : p.hisobot ? (
                <Link to={`/natija/${p.hisobot}`} className="text-brand hover:underline">
                  natija
                </Link>
              ) : null}
              {p.havola?.startsWith('http') && (
                <a href={p.havola} target="_blank" rel="noreferrer" className="truncate text-xs text-slate-400 hover:underline">
                  asl post
                </a>
              )}
            </li>
          ))}
        </ul>
      </Card>

      <SplitForm d={d} onDone={(nid) => (nid ? setTick((t) => t + 1) : null)} />
      <NotAdvertiser d={d} />
    </div>
  )
}

function SplitForm({ d, onDone }: { d: AdvertiserProfile; onDone: (id: string | null) => void }) {
  const [picked, setPicked] = useState<string[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const navigate = useNavigate()
  if (d.aliaslar.length < 2) return null

  async function submit() {
    setBusy(true)
    setError(null)
    try {
      const r = await splitAdvertiser(d.id, picked)
      onDone(r.id)
      navigate(`/beruvchi/${encodeURIComponent(r.id)}`)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card>
      <SectionTitle>Qo'lda ajratish</SectionTitle>
      <p className="mt-1 text-sm text-slate-500">
        Boshqa brend bo'lgan nomlarni belgilang: ular alohida reklama beruvchi bo'ladi (audit logga yoziladi).
      </p>
      <div className="mt-3 flex flex-wrap gap-3 text-sm">
        {d.aliaslar.map((a) => (
          <label key={a.nom} className="inline-flex items-center gap-1.5">
            <input
              type="checkbox"
              checked={picked.includes(a.nom)}
              onChange={(e) => setPicked((p) => (e.target.checked ? [...p, a.nom] : p.filter((x) => x !== a.nom)))}
            />
            {a.nom} <span className="text-slate-400">({a.soni})</span>
          </label>
        ))}
      </div>
      <div className="mt-3 flex items-center gap-3">
        <Button variant="ikkinchi" onClick={submit} loading={busy} disabled={picked.length === 0 || picked.length >= d.aliaslar.length}>
          Ajratish
        </Button>
        {error && <span className="text-sm text-qizil">{error}</span>}
      </div>
    </Card>
  )
}

/** "Bu reklama beruvchi emas": umumiy so'z, interfeys nomi va h.k. Audit logga yoziladi; ro'yxat sahifasida qayta tiklanadi. */
function NotAdvertiser({ d }: { d: AdvertiserProfile }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const navigate = useNavigate()

  async function submit() {
    if (!window.confirm(`«${d.nomi}» reklama beruvchi emas deb belgilansinmi? Keyin «Reklama beruvchilar» sahifasida qayta tiklash mumkin.`)) return
    setBusy(true)
    setError(null)
    try {
      await rejectAdvertiser(d.id, true)
      navigate('/beruvchilar')
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card>
      <SectionTitle>Bu reklama beruvchi emas</SectionTitle>
      <p className="mt-1 text-sm text-slate-500">
        Oddiy so'z, telefon interfeysi yoki xato o'qilgan nom bo'lsa: uning nomlari postlardan olib tashlanadi (audit logga yoziladi,
        qayta tiklanadi).
      </p>
      <div className="mt-3 flex items-center gap-3">
        <Button variant="ikkinchi" onClick={submit} loading={busy}>
          Bu reklama beruvchi emas
        </Button>
        {error && <span className="text-sm text-qizil">{error}</span>}
      </div>
    </Card>
  )
}
