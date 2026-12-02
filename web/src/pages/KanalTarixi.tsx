// Kanal tarixi: kanalning oxirgi postlari skanerlanadi. Asosiy dalil: bir xil shoshirish iborasi ko'p kunda.
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { useSearchParams } from 'react-router'
import { DarajaBelgi, DarajaIkonka } from '../components/DarajaBelgi'
import { BoshHolat, Card, INPUT, Maydon, SahifaSarlavha, Sarlavha, Spinner, Stat, Tugma, XatoBlok } from '../components/ui'
import { kanalSkanerBoshla, kanalSkanerHolati, metaOl } from '../lib/api'
import { DARAJA_KLASS } from '../lib/daraja'
import { DARAJA_MATN, foiz, sana } from '../lib/format'
import { namunaKanal, type Meta } from '../lib/mock'
import type { Daraja, KanalSkaner } from '../lib/types'

const NAMUNA_ID = 'namuna'
const DARAJALAR: Daraja[] = ['QIZIL', 'SARIQ', 'YASHIL']
const HOLAT_MATNI: Record<string, string> = {
  kutilmoqda: 'Navbatda…',
  ishlamoqda: "Postlar yuklanmoqda va tekshirilmoqda…",
}

export function KanalTarixi() {
  const [params, setParams] = useSearchParams()
  const jobId = params.get('skaner')
  const [kanal, setKanal] = useState('')
  const [limit, setLimit] = useState(40)
  const [manba, setManba] = useState('auto')
  const [serverJob, setJob] = useState<KanalSkaner | null>(null)
  const [xato, setXato] = useState<string | null>(null)
  const [boshlanmoqda, setBoshlanmoqda] = useState(false)
  const [soniya, setSoniya] = useState(0)

  // Skaner holatini har 1,5 soniyada so'rash ("tayyor" yoki "xato" bo'lguncha).
  useEffect(() => {
    if (!jobId || jobId === NAMUNA_ID) return
    let bekor = false
    let t: ReturnType<typeof setTimeout>
    const boshlandi = Date.now()
    const sor = async () => {
      try {
        const j = await kanalSkanerHolati(jobId)
        if (bekor) return
        setJob(j)
        setSoniya(Math.round((Date.now() - boshlandi) / 1000))
        if (j.holat === 'kutilmoqda' || j.holat === 'ishlamoqda') t = setTimeout(sor, 1500)
      } catch (e) {
        if (!bekor) setXato(e instanceof Error ? e.message : String(e))
      }
    }
    sor()
    return () => {
      bekor = true
      clearTimeout(t)
    }
  }, [jobId])

  async function boshla(e: FormEvent) {
    e.preventDefault()
    if (!kanal.trim()) return
    setBoshlanmoqda(true)
    setXato(null)
    setJob(null)
    try {
      const j = await kanalSkanerBoshla(kanal.trim(), limit, manba)
      setJob(j)
      setSoniya(0)
      setParams({ skaner: j.id })
    } catch (err) {
      setXato(err instanceof Error ? err.message : String(err))
    } finally {
      setBoshlanmoqda(false)
    }
  }

  const job = jobId === NAMUNA_ID ? namunaKanal : serverJob
  const ishlamoqda = job !== null && (job.holat === 'kutilmoqda' || job.holat === 'ishlamoqda')

  return (
    <div className="space-y-5">
      <SahifaSarlavha
        title="Kanal tarixi"
        tavsif="Bitta post emas, kanalning oxirgi postlari: qoidabuzarlik ulushi va takroriy «faqat bugun»."
      />

      <Card>
        <form onSubmit={boshla} className="grid items-end gap-3 sm:grid-cols-[1fr_auto_auto_auto]">
          <Maydon label="Telegram kanal">
            <input
              value={kanal}
              onChange={(e) => setKanal(e.target.value)}
              placeholder="@kanal_nomi yoki https://t.me/kanal_nomi"
              className={`${INPUT} text-base`}
            />
          </Maydon>
          <Maydon label="Postlar">
            <select value={limit} onChange={(e) => setLimit(Number(e.target.value))} className={INPUT}>
              {[20, 40, 100, 200].map((n) => (
                <option key={n} value={n}>
                  oxirgi {n}
                </option>
              ))}
            </select>
          </Maydon>
          <Maydon label="Manba">
            <select value={manba} onChange={(e) => setManba(e.target.value)} className={INPUT}>
              <option value="auto">Avtomatik</option>
              <option value="internet">Faqat internet</option>
              <option value="kesh">Faqat kesh</option>
            </select>
          </Maydon>
          <Tugma type="submit" disabled={!kanal.trim() || ishlamoqda} yuklanmoqda={boshlanmoqda} className="py-2.5">
            Skanerlash
          </Tugma>
        </form>
        {!job && !jobId && (
          <p className="mt-3 text-sm text-slate-500">
            Server ishlamasa{' '}
            <button type="button" onClick={() => setParams({ skaner: NAMUNA_ID })} className="font-medium text-brand hover:underline">
              namuna natijani ko'ring
            </button>
            .
          </p>
        )}
      </Card>

      {xato && <XatoBlok sarlavha="Skaner ishlamadi">{xato}</XatoBlok>}

      {ishlamoqda && (
        <Card className="flex items-center gap-4">
          <Spinner className="size-8 text-brand" />
          <div>
            <p className="font-semibold">
              @{job.kanal}: {HOLAT_MATNI[job.holat]}
            </p>
            <p className="text-sm text-slate-500">
              {soniya} soniya · oxirgi {job.limit} ta post. Bir necha soniyadan bir daqiqagacha davom etadi.
            </p>
          </div>
        </Card>
      )}

      {job?.holat === 'xato' && <XatoBlok sarlavha={`@${job.kanal} skanerlanmadi`}>{job.xato}</XatoBlok>}

      {job?.holat === 'tayyor' && job.natija && <Natija job={job} />}

      {!job && !jobId && !xato && (
        <BoshHolat title="Kanal nomini kiriting">
          Masalan, do'kon yoki e'lonlar kanali. Ochiq kanallar internetdan, yig'ilganlari keshdan o'qiladi.
        </BoshHolat>
      )}
    </div>
  )
}

function Natija({ job }: { job: KanalSkaner }) {
  const n = job.natija!
  const [meta, setMeta] = useState<Meta | null>(null)
  const [filtr, setFiltr] = useState<Daraja | null>(null)
  const royxatRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    metaOl().then(setMeta)
  }, [])

  const qoidaNomi = (id: string) => meta?.qoidalar.find((q) => q.id === id)?.nomi ?? id
  const qoidalar = Object.entries(n.qoidalar).sort((a, b) => b[1] - a[1])
  const maxQoida = Math.max(1, ...qoidalar.map(([, v]) => v))
  const jamiDaraja = DARAJALAR.reduce((s, d) => s + (n.daraja[d] ?? 0), 0)
  const postlar = filtr ? n.postlar_royxati.filter((p) => p.daraja === filtr) : n.postlar_royxati
  const kanalTuri = n.kanal_turi ? (meta?.kanal_turlari[n.kanal_turi] ?? n.kanal_turi) : null

  return (
    <div className="space-y-5">
      {/* Sarlavha */}
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <h2 className="text-xl font-bold">@{job.kanal}</h2>
        {(n.kanal_nomi || kanalTuri) && (
          <span className="text-slate-600">{[n.kanal_nomi, kanalTuri].filter(Boolean).join(' · ')}</span>
        )}
        <span
          className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${
            n.manba === 'internet' ? 'bg-brand-bg text-brand' : 'bg-slate-100 text-slate-600'
          }`}
        >
          {n.manba === 'internet' ? 'Internetdan' : 'Keshdan'}
        </span>
      </div>
      {n.manba === 'kesh' && job.xato?.startsWith('internet') && (
        <p className="-mt-3 text-sm text-slate-500">Internet orqali o'qib bo'lmadi, oldin yig'ilgan postlar ishlatildi.</p>
      )}

      {/* Asosiy raqamlar */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Postlar" qiymat={n.postlar} />
        <Stat label="Reklama postlari" qiymat={n.reklama_postlar} izoh={n.postlar ? foiz(n.reklama_postlar / n.postlar) : undefined} />
        <Stat
          label="Qoidabuzarlik ulushi"
          qiymat={foiz(n.qoidabuzarlik_ulushi)}
          izoh="reklama postlari ichida"
          urg={n.qoidabuzarlik_ulushi >= 0.5 ? 'border-qizil/40' : undefined}
        />
        <Stat label="Xavf balli" qiymat={`${n.xavf_balli.toFixed(1)} / 3`} izoh="0 toza, 3 hammasi QIZIL" />
      </div>

      {/* Takroriy shoshirish: eng kuchli dalil */}
      {n.takroriy_shoshirish.length > 0 && (
        <section className="rounded-2xl border-2 border-sariq bg-sariq-bg p-5 sm:p-6">
          <div className="mb-4 flex items-center gap-2 text-sariq">
            <DarajaIkonka daraja="SARIQ" className="size-6" />
            <h2 className="text-lg font-bold text-slate-900">Takroriy shoshirish</h2>
            <span className="text-sm font-medium text-slate-700">· kuchli dalil</span>
          </div>
          <ul className="space-y-4">
            {n.takroriy_shoshirish.map((t) => (
              <li key={t.ibora} className="rounded-xl bg-white p-4">
                <div className="flex flex-wrap items-baseline gap-x-3">
                  <span className="text-xl font-bold">«{t.ibora}»</span>
                  <span className="font-semibold text-sariq">{t.kunlar_soni} xil kunda</span>
                </div>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {t.kunlar.map((k, i) => {
                    const h = t.postlar[i]
                    const cls = 'rounded-md border border-slate-200 bg-slate-50 px-2 py-0.5 font-mono text-xs'
                    return h ? (
                      <a key={k + i} href={h} target="_blank" rel="noreferrer noopener" className={`${cls} hover:border-slate-400`}>
                        {sana(k)} ↗
                      </a>
                    ) : (
                      <span key={k + i} className={cls}>
                        {sana(k)}
                      </span>
                    )
                  })}
                </div>
                <p className="mt-2 text-sm text-slate-600">{t.izoh}</p>
              </li>
            ))}
          </ul>
        </section>
      )}

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        {/* Darajalar taqsimoti */}
        <Card>
          <Sarlavha className="mb-4">Reklama postlari darajasi</Sarlavha>
          {jamiDaraja === 0 ? (
            <p className="text-sm text-slate-500">Reklama posti topilmadi.</p>
          ) : (
            <>
              <div className="flex h-6 gap-0.5 overflow-hidden rounded-md" role="img" aria-label="Darajalar taqsimoti">
                {DARAJALAR.filter((d) => n.daraja[d]).map((d) => (
                  <div
                    key={d}
                    title={`${d}: ${n.daraja[d]} ta (${foiz((n.daraja[d] ?? 0) / jamiDaraja)})`}
                    style={{ width: `${((n.daraja[d] ?? 0) / jamiDaraja) * 100}%`, background: CHART_RANG[d] }}
                  />
                ))}
              </div>
              <ul className="mt-4 space-y-2">
                {DARAJALAR.map((d) => (
                  <li key={d}>
                    <button
                      type="button"
                      onClick={() => {
                        setFiltr(d)
                        royxatRef.current?.scrollIntoView({ behavior: 'smooth' })
                      }}
                      className="flex w-full items-center gap-3 rounded-lg px-2 py-1 text-sm hover:bg-slate-50"
                    >
                      <span className={DARAJA_KLASS[d].matn}>
                        <DarajaIkonka daraja={d} className="size-4" />
                      </span>
                      <span className="font-medium">{d}</span>
                      <span className="hidden truncate text-slate-500 sm:inline">{DARAJA_MATN[d].tavsif}</span>
                      <span className="ml-auto font-semibold tabular-nums">{n.daraja[d] ?? 0}</span>
                      <span className="w-10 text-right text-slate-500 tabular-nums">{foiz((n.daraja[d] ?? 0) / jamiDaraja)}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </>
          )}
        </Card>

        {/* Eng ko'p qoidalar */}
        <Card>
          <Sarlavha className="mb-4">Eng ko'p uchragan qoidabuzarliklar</Sarlavha>
          {qoidalar.length === 0 ? (
            <p className="text-sm text-slate-500">Qoidabuzarlik topilmadi.</p>
          ) : (
            <ul className="space-y-3">
              {qoidalar.slice(0, 8).map(([id, soni]) => (
                <li key={id} title={`${id}: ${soni} ta post`}>
                  <div className="mb-1 flex justify-between gap-3 text-sm">
                    <span className="min-w-0 truncate text-slate-700">{qoidaNomi(id)}</span>
                    <span className="font-semibold tabular-nums">{soni}</span>
                  </div>
                  <div className="h-2 rounded-full bg-slate-100">
                    <div className="h-2 rounded-full bg-brand" style={{ width: `${(soni / maxQoida) * 100}%` }} />
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      {/* Eng og'ir postlar */}
      {n.eng_ogir.length > 0 && (
        <Card>
          <Sarlavha className="mb-3">Eng og'ir postlar</Sarlavha>
          <PostRoyxat postlar={n.eng_ogir} qoidaNomi={qoidaNomi} />
        </Card>
      )}

      {/* Barcha postlar */}
      <div ref={royxatRef} className="scroll-mt-20">
        <Card>
          <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
            <Sarlavha>Barcha postlar · {postlar.length}</Sarlavha>
            <div className="flex rounded-lg border border-slate-300 p-0.5 text-sm">
              {([null, ...DARAJALAR] as (Daraja | null)[]).map((d) => (
                <button
                  key={d ?? 'hammasi'}
                  type="button"
                  onClick={() => setFiltr(d)}
                  className={`rounded-md px-3 py-1 font-medium ${filtr === d ? 'bg-slate-900 text-white' : 'text-slate-600 hover:bg-slate-100'}`}
                >
                  {d ?? 'Hammasi'}
                </button>
              ))}
            </div>
          </div>
          {postlar.length === 0 ? (
            <p className="py-6 text-center text-sm text-slate-500">Bu darajada post yo'q.</p>
          ) : (
            <PostRoyxat postlar={postlar} qoidaNomi={qoidaNomi} />
          )}
        </Card>
      </div>
    </div>
  )
}

const CHART_RANG: Record<Daraja, string> = {
  QIZIL: 'var(--color-qizil)',
  SARIQ: 'var(--color-sariq-chart)',
  YASHIL: 'var(--color-yashil)',
}

function PostRoyxat({
  postlar,
  qoidaNomi,
}: {
  postlar: { havola: string | null; sana: string; daraja: Daraja; qoidalar: string[]; matn: string; reklama_ehtimoli?: string }[]
  qoidaNomi: (id: string) => string
}) {
  return (
    <ul className="divide-y divide-slate-100">
      {postlar.map((p, i) => (
        <li key={(p.havola ?? '') + i} className="flex gap-3 py-3">
          <div className="w-24 shrink-0 space-y-1">
            <DarajaBelgi daraja={p.daraja} />
            <div className="text-xs text-slate-500">{sana(p.sana)}</div>
          </div>
          <div className="min-w-0 flex-1">
            <p className="line-clamp-3 text-sm whitespace-pre-line text-slate-800">{p.matn}</p>
            <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-500">
              {p.qoidalar.map((q) => (
                <span key={q} className="rounded bg-slate-100 px-1.5 py-0.5">
                  {qoidaNomi(q)}
                </span>
              ))}
              {p.reklama_ehtimoli === 'reklama_emas' && <span>reklama emas</span>}
              {p.havola && (
                <a href={p.havola} target="_blank" rel="noreferrer noopener" className="font-medium text-brand hover:underline">
                  Postni ochish ↗
                </a>
              )}
            </div>
          </div>
        </li>
      ))}
    </ul>
  )
}
