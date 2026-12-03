// Kuzatuv: tizim o'zi kuzatadigan manbalarda topilgan qoidabuzarliklar (bildirishnomalar) va manbalar ro'yxati.
import { useEffect, useState, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router'
import { DarajaIkonka } from '../components/DarajaBelgi'
import { Kreativ } from '../components/Kreativ'
import { ManbalarBoshqaruvi } from '../components/ManbalarBoshqaruvi'
import { PlatformaIkonka } from '../components/Platforma'
import { TurBelgisi, TurSababi, TurTugmalari } from '../components/PostTuri'
import { BoshHolat, Card, INPUT, Tugma, XatoBlok, Yuklanmoqda } from '../components/ui'
import { metaOl } from '../lib/api'
import { DARAJA_KLASS } from '../lib/daraja'
import { davomiylik, nisbiyVaqt, qisqaSon, son } from '../lib/format'
import {
  B_HOLAT,
  B_HOLAT_KLASS,
  bildirishnomalarOl,
  filtrla,
  hammasiniOqilganQil,
  manbalarOl,
  MATERIAL,
  oddiyPostlarOl,
  PLATFORMA,
  saralash,
  yangilanishniKuzat,
  type BFiltr,
  type BildirishnomaQator,
  type KuzatuvManbasi,
  type OddiyPost,
  type Platforma,
  type Saralash,
} from '../lib/kuzatuv'
import type { Meta } from '../lib/mock'
import type { Daraja } from '../lib/types'

/** bolim berilsa (menyudagi Navbat yoki Manbalar), faqat shu bo'lim ko'rinadi, ichki tablar yashiriladi. */
export function Kuzatuv({ bolim }: { bolim?: 'bildirishnomalar' | 'manbalar' } = {}) {
  const [sp, setSp] = useSearchParams()
  const tab = bolim ?? (sp.get('tab') === 'manbalar' ? 'manbalar' : 'bildirishnomalar')
  const [qatorlar, setQatorlar] = useState<BildirishnomaQator[] | null>(null)
  const [manbalar, setManbalar] = useState<KuzatuvManbasi[] | null>(null)
  const [namuna, setNamuna] = useState(false)
  const [xato, setXato] = useState<string | null>(null)

  useEffect(() => {
    let bekor = false
    const yukla = () => {
      bildirishnomalarOl()
        .then((r) => {
          if (bekor) return
          setQatorlar(r.bildirishnomalar)
          setNamuna(r.namuna)
          setXato(null)
        })
        .catch((e) => !bekor && setXato(e instanceof Error ? e.message : String(e)))
      manbalarOl()
        .then((r) => !bekor && setManbalar(r.data))
        .catch(() => {})
    }
    yukla()
    const t = setInterval(yukla, 20_000) // yangi bildirishnomalar o'zi paydo bo'ladi
    const off = yangilanishniKuzat(yukla)
    return () => {
      bekor = true
      clearInterval(t)
      off()
    }
  }, [])

  const set = (k: string, v: string) => {
    if (k === '*') return setSp({}, { replace: true })
    const n = new URLSearchParams(sp)
    if (v) n.set(k, v)
    else n.delete(k)
    setSp(n, { replace: true })
  }

  const oqilmagan = qatorlar?.filter((q) => !q.oqilgan).length ?? 0

  return (
    <div className="space-y-5">
      {/* Bo'limlar (menyudan bitta bo'lim ochilganda yashirin) */}
      <div className={`flex gap-1 border-b border-slate-200 ${bolim ? 'hidden' : ''}`}>
        <TabTugma faol={tab === 'bildirishnomalar'} onClick={() => setSp({}, { replace: true })}>
          Bildirishnomalar
          {oqilmagan > 0 && (
            <span className="rounded-full bg-qizil px-1.5 py-0.5 text-xs leading-none font-bold text-white">{oqilmagan}</span>
          )}
        </TabTugma>
        <TabTugma faol={tab === 'manbalar'} onClick={() => setSp({ tab: 'manbalar' }, { replace: true })}>
          Kuzatuvdagi manbalar
          {manbalar && <span className="text-slate-400">{manbalar.length}</span>}
        </TabTugma>
      </div>

      {xato && <XatoBlok>{xato}</XatoBlok>}

      {tab === 'bildirishnomalar' ? (
        qatorlar === null ? (
          !xato && <Yuklanmoqda />
        ) : (
          <Royxat qatorlar={qatorlar} manbalar={manbalar ?? []} namuna={namuna} sp={sp} set={set} />
        )
      ) : manbalar === null ? (
        <Yuklanmoqda />
      ) : (
        <div className="space-y-5">
          <ManbalarBoshqaruvi manbalar={manbalar} namuna={namuna} />
          <Manbalar manbalar={manbalar} />
        </div>
      )}
    </div>
  )
}

function TabTugma({ faol, onClick, children }: { faol: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`-mb-px flex items-center gap-2 border-b-2 px-3 py-2.5 text-sm font-semibold transition ${
        faol ? 'border-brand text-brand' : 'border-transparent text-slate-600 hover:text-slate-900'
      }`}
    >
      {children}
    </button>
  )
}

// ------------------------------------------------------------------ bildirishnomalar

const HOLATLAR: { k: string; nomi: string }[] = [
  { k: 'faol', nomi: "Ko'rib chiqilmagan" },
  { k: 'yangi', nomi: 'Faqat yangilari' },
  { k: 'korilmoqda', nomi: "Ko'rib chiqilmoqda" },
  { k: 'tasdiqlangan', nomi: 'Tasdiqlangan' },
  { k: 'rad_etilgan', nomi: 'Asossiz deb topilgan' },
  { k: 'hammasi', nomi: 'Hammasi' },
]

const SARALASH: Record<Saralash, string> = {
  yangi: 'Eng yangisi',
  ogir: "Eng og'iri",
  auditoriya: "Ko'p ko'rilgani",
}

function Royxat({
  qatorlar,
  manbalar,
  namuna,
  sp,
  set,
}: {
  qatorlar: BildirishnomaQator[]
  manbalar: KuzatuvManbasi[]
  namuna: boolean
  sp: URLSearchParams
  set: (k: string, v: string) => void
}) {
  const [belgilanmoqda, setBelgilanmoqda] = useState(false)
  const holatP = sp.get('holat') ?? 'faol'
  const tartib = (sp.get('tartib') as Saralash) || 'ogir' // QIZIL birinchi (inspektor navbati)
  const f: BFiltr = {
    holat: holatP === 'hammasi' ? undefined : (holatP as BFiltr['holat']),
    platforma: (sp.get('platforma') as Platforma) || undefined,
    daraja: (sp.get('daraja') as Daraja) || undefined,
    q: sp.get('q') || undefined,
    tur: sp.get('tur') === 'reklama' || sp.get('tur') === 'noaniq' ? (sp.get('tur') as BFiltr['tur']) : undefined,
  }
  const oddiyRejim = sp.get('tur') === 'oddiy'
  const manbaId = sp.get('manba')
  const manba = manbaId ? manbalar.find((m) => m.id === manbaId) : undefined
  const asosiy = manbaId ? qatorlar.filter((q) => q.manba.id === manbaId) : qatorlar
  const korinadi = saralash(filtrla(asosiy, f), tartib)
  const oqilmagan = qatorlar.filter((q) => !q.oqilgan)
  // Sonlar: boshqa filtrlar saqlangan holda shu tanlov qancha beradi.
  const holatSoni = (k: string) => filtrla(asosiy, { ...f, holat: k === 'hammasi' ? undefined : (k as BFiltr['holat']) }).length
  const platformaSoni = (p?: Platforma) => filtrla(asosiy, { ...f, platforma: p }).length
  const platformalar = (Object.keys(PLATFORMA) as Platforma[]).filter((p) => asosiy.some((q) => q.manba.platforma === p))
  const filtrBor = holatP !== 'faol' || f.platforma || f.daraja || f.q || f.tur || oddiyRejim || manbaId || tartib !== 'ogir'

  async function hammasi() {
    setBelgilanmoqda(true)
    try {
      await hammasiniOqilganQil(qatorlar, namuna)
    } finally {
      setBelgilanmoqda(false)
    }
  }

  return (
    <div className="space-y-4">
      {/* Platformalar: asosiy filtr, ochiq turadi */}
      <div className="-mx-4 overflow-x-auto px-4 sm:mx-0 sm:px-0">
        <div className="flex gap-2" role="group" aria-label="Platforma">
          <Chip faol={!f.platforma} onClick={() => set('platforma', '')} soni={platformaSoni(undefined)}>
            Hammasi
          </Chip>
          {platformalar.map((p) => (
            <Chip key={p} faol={f.platforma === p} onClick={() => set('platforma', p)} soni={platformaSoni(p)}>
              <PlatformaIkonka platforma={p} />
              {PLATFORMA[p]}
            </Chip>
          ))}
        </div>
      </div>

      {/* Qolgan filtrlar: bitta qatorda */}
      <div className="flex flex-wrap items-center gap-2">
        <div className="relative min-w-52 flex-1 sm:max-w-xs">
          <svg viewBox="0 0 24 24" className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-slate-400" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden>
            <circle cx="11" cy="11" r="7" />
            <path d="M20 20l-3.5-3.5" />
          </svg>
          <input
            type="search"
            value={sp.get('q') ?? ''}
            onChange={(e) => set('q', e.target.value)}
            placeholder="Manba yoki so'z bo'yicha qidirish"
            className={`${INPUT} pl-9`}
          />
        </div>
        <Tanlov label="Holat" value={holatP} onChange={(v) => set('holat', v === 'faol' ? '' : v)}>
          {HOLATLAR.map((h) => (
            <option key={h.k} value={h.k}>
              {h.nomi} ({holatSoni(h.k)})
            </option>
          ))}
        </Tanlov>
        <Tanlov label="Post turi" value={sp.get('tur') ?? ''} onChange={(v) => set('tur', v)}>
          <option value="">Reklama va noaniq</option>
          <option value="reklama">Faqat reklama</option>
          <option value="noaniq">Faqat noaniq</option>
          <option value="oddiy">Oddiy postlar (tahlil qilinmagan)</option>
        </Tanlov>
        <Tanlov label="Daraja" value={f.daraja ?? ''} onChange={(v) => set('daraja', v)}>
          <option value="">Barcha darajalar</option>
          <option value="QIZIL">Faqat QIZIL</option>
          <option value="SARIQ">Faqat SARIQ</option>
        </Tanlov>
        <Tanlov label="Tartib" value={tartib} onChange={(v) => set('tartib', v === 'ogir' ? '' : v)}>
          {Object.entries(SARALASH).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </Tanlov>
        {oqilmagan.length > 0 && (
          <Tugma tur="oddiy" className="ml-auto" yuklanmoqda={belgilanmoqda} onClick={hammasi}>
            Hammasini o'qilgan qilish
          </Tugma>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-slate-500">
        <span>
          {oddiyRejim ? (
            "Oddiy postlar: tasnif bo'yicha reklama emas, tahlil qilinmagan"
          ) : (
            <>
              <span className="font-semibold text-slate-800">{korinadi.length}</span> ta bildirishnoma
            </>
          )}
          {manba && (
            <>
              {' '}
              · faqat <span className="font-semibold text-slate-800">{manba.nomi}</span>
            </>
          )}
        </span>
        {filtrBor && (
          <button type="button" onClick={() => set('*', '')} className="font-medium text-brand hover:underline">
            Filtrlarni tozalash
          </button>
        )}
      </div>

      {oddiyRejim ? (
        <OddiyRoyxat platforma={f.platforma} q={f.q} namuna={namuna} />
      ) : korinadi.length === 0 ? (
        <BoshHolat title={holatP === 'faol' && !filtrBor ? "Ko'rib chiqilmagan bildirishnoma yo'q" : "Bu filtr bo'yicha bildirishnoma yo'q"}>
          Tizim kuzatishda davom etmoqda. Yangi qoidabuzarlik topilsa, shu yerda paydo bo'ladi.
        </BoshHolat>
      ) : (
        <ul className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {korinadi.map((q) => (
            <Karta key={q.id} q={q} />
          ))}
        </ul>
      )}
    </div>
  )
}

/** Oddiy postlar: tasnif bo'yicha reklama emas, tahlil qilinmagan. Inspektor "Bu reklama" desa tahlil qilinadi. */
function OddiyRoyxat({ platforma, q, namuna }: { platforma?: Platforma; q?: string; namuna: boolean }) {
  const [royxat, setRoyxat] = useState<OddiyPost[] | null>(null)
  useEffect(() => {
    let bekor = false
    const yukla = () =>
      oddiyPostlarOl()
        .then((r) => !bekor && setRoyxat(r))
        .catch(() => !bekor && setRoyxat([]))
    yukla()
    const off = yangilanishniKuzat(yukla)
    return () => {
      bekor = true
      off()
    }
  }, [])
  if (royxat === null) return <Yuklanmoqda />
  const qq = (q ?? '').trim().toLowerCase()
  const korinadi = royxat.filter(
    (r) =>
      (!platforma || r.platforma === platforma) &&
      (!qq || [r.manba.nomi, r.kanal, r.kirish.caption, r.tasnif.sabab].join(' ').toLowerCase().includes(qq)),
  )
  if (korinadi.length === 0)
    return (
      <BoshHolat title="Oddiy post yo'q">
        Reklama emas deb topilgan postlar shu yerda sababi bilan ko'rinadi. Ular tahlil qilinmaydi.
      </BoshHolat>
    )
  return (
    <Card className="overflow-hidden p-0! sm:p-0!">
      <ul className="divide-y divide-slate-100">
        {korinadi.map((r) => (
          <li key={r.id} className="flex flex-col gap-2 px-4 py-3.5 sm:px-5">
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
              <PlatformaIkonka platforma={r.platforma} className="size-4 text-slate-500" />
              <span className="font-semibold text-slate-900">{r.manba.nomi}</span>
              <TurBelgisi tasnif={{ ...r.tasnif, inspektor_turi: r.inspektor_turi }} />
              {r.demo && <span className="rounded bg-violet-700 px-1.5 py-0.5 text-[10px] font-bold text-white">DEMO</span>}
              <span className="ml-auto text-xs text-slate-500">{nisbiyVaqt(r.vaqt)}</span>
            </div>
            {r.kirish.caption && <p className="line-clamp-2 text-sm text-slate-700">{r.kirish.caption}</p>}
            <TurSababi tasnif={r.tasnif} />
            <div className="flex flex-wrap items-center gap-3">
              <TurTugmalari
                tasnif={{ ...r.tasnif, inspektor_turi: r.inspektor_turi }}
                post={{ platforma: r.platforma, kanal: r.kanal, post_id: r.post_id }}
                namuna={namuna}
              />
              {r.qayta_tahlil && (
                <Link to={`/natija/${r.qayta_tahlil.hisobot}`} className="text-xs font-semibold text-brand hover:underline">
                  Tahlil: {r.qayta_tahlil.daraja} →
                </Link>
              )}
              {r.havola && (
                <a href={r.havola} target="_blank" rel="noreferrer" className="ml-auto text-xs font-medium text-slate-500 hover:text-brand hover:underline">
                  Asl post ↗
                </a>
              )}
            </div>
          </li>
        ))}
      </ul>
    </Card>
  )
}

function Chip({ faol, onClick, soni, children }: { faol: boolean; onClick: () => void; soni: number; children: ReactNode }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={faol}
      className={`flex shrink-0 items-center gap-1.5 rounded-full border px-3.5 py-1.5 text-sm font-medium whitespace-nowrap transition ${
        faol ? 'border-slate-900 bg-slate-900 text-white' : 'border-slate-300 bg-white text-slate-700 hover:border-slate-400 hover:bg-slate-50'
      }`}
    >
      {children}
      <span className={`text-xs tabular-nums ${faol ? 'text-white/70' : 'text-slate-400'}`}>{soni}</span>
    </button>
  )
}

function Tanlov({ label, value, onChange, children }: { label: string; value: string; onChange: (v: string) => void; children: ReactNode }) {
  return (
    <select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)} className={`${INPUT} w-auto!`}>
      {children}
    </select>
  )
}

/** Bildirishnoma kartasi: kreativ, manba, nima buzilgani, qoidabuzar so'zlar, moddalar. */
function Karta({ q }: { q: BildirishnomaQator }) {
  const k = DARAJA_KLASS[q.daraja]
  const m = q.material
  return (
    <li className="min-w-0">
      <Link
        to={`/kuzatuv/${q.id}`}
        className={`group flex h-full flex-col overflow-hidden rounded-2xl border bg-white shadow-sm transition hover:-translate-y-0.5 hover:shadow-md ${
          q.oqilgan ? 'border-slate-200' : 'border-brand/40 ring-1 ring-brand/20'
        }`}
      >
        <div className="relative">
          <Kreativ material={m} platforma={q.manba.platforma} matn={q.matn_boshi} className="aspect-[16/10]" />
          <span className={`absolute top-3 left-3 inline-flex items-center gap-1 rounded-md bg-white/95 px-2 py-1 text-xs font-bold shadow-sm ${k.matn}`}>
            <DarajaIkonka daraja={q.daraja} className="size-3.5" />
            {q.daraja}
          </span>
          {!q.oqilgan && (
            <span className="absolute top-3 right-3 rounded-md bg-brand px-2 py-1 text-xs font-semibold text-white shadow-sm">Yangi</span>
          )}
          <span className="absolute bottom-3 left-3 rounded-md bg-slate-900/75 px-2 py-0.5 text-xs font-medium text-white">
            {MATERIAL[m.tur]}
            {m.davomiylik_s !== undefined && ` · ${davomiylik(m.davomiylik_s)}`}
            {m.efir && ` · ${m.efir}`}
          </span>
          {m.video_qolda && (
            <span className="absolute right-3 bottom-3 rounded-md bg-amber-500 px-2 py-0.5 text-xs font-semibold text-white">
              Video qo'lda yuklansin
            </span>
          )}
        </div>

        <div className="flex flex-1 flex-col gap-2.5 p-4">
          <div className="flex items-center gap-2 text-sm">
            <span className="flex size-7 shrink-0 items-center justify-center rounded-full bg-slate-100 text-slate-700">
              <PlatformaIkonka platforma={q.manba.platforma} />
            </span>
            <span className="min-w-0 truncate">
              <span className="font-semibold text-slate-800">{q.manba.nomi}</span>
              {q.manba.auditoriya !== null && <span className="text-slate-500"> · {qisqaSon(q.manba.auditoriya)}</span>}
            </span>
            {q.demo && (
              <span className="shrink-0 rounded bg-violet-700 px-1.5 py-0.5 text-[10px] font-bold tracking-wide text-white">DEMO</span>
            )}
            <span className="ml-auto shrink-0 text-xs text-slate-500">{nisbiyVaqt(q.yaratilgan)}</span>
          </div>

          <h3 className={`line-clamp-2 leading-snug ${q.oqilgan ? 'font-medium text-slate-800' : 'font-semibold text-slate-900'}`}>
            {q.sarlavha}
          </h3>
          {q.tasnif && (
            <div className="flex items-start gap-2">
              <TurBelgisi tasnif={q.tasnif} className="shrink-0" />
              <TurSababi tasnif={q.tasnif} className="line-clamp-2" />
            </div>
          )}

          {q.parchalar.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {q.parchalar.map((p) => (
                <mark key={p} className={`rounded px-1.5 py-0.5 text-xs text-slate-900 ${k.mark}`}>
                  {p}
                </mark>
              ))}
            </div>
          )}

          <div className="mt-auto flex flex-wrap items-center gap-1.5 border-t border-slate-100 pt-3 text-xs">
            <span className="text-slate-500">
              {q.moddalar.slice(0, 3).map((x) => `${x}-m.`).join(', ')}
              {q.moddalar.length > 3 && ` +${q.moddalar.length - 3}`}
            </span>
            {q.topilmalar > 1 && <span className="text-slate-500">· {q.topilmalar} ta buzilish</span>}
            {q.tahlil_rejimi && <span className="text-slate-400">· {q.tahlil_rejimi}</span>}
            {!!q.taxminlar && <span className="text-slate-400">· {q.taxminlar} tekshirilmagan taxmin</span>}
            <span className="ml-auto flex gap-1.5">
              {q.takroriy > 0 && <span className="rounded bg-sariq-bg px-1.5 py-0.5 font-medium text-sariq">takroriy</span>}
              {q.holat !== 'yangi' && (
                <span className={`rounded px-1.5 py-0.5 font-medium ${B_HOLAT_KLASS[q.holat]}`}>{B_HOLAT[q.holat]}</span>
              )}
            </span>
          </div>
        </div>
      </Link>
    </li>
  )
}

// ------------------------------------------------------------------ manbalar

function Manbalar({ manbalar }: { manbalar: KuzatuvManbasi[] }) {
  const [meta, setMeta] = useState<Meta | null>(null)
  useEffect(() => {
    metaOl().then(setMeta)
  }, [])
  const tur = (t: string) => meta?.kanal_turlari[t] ?? t
  const tartib = [...manbalar].sort((a, b) => b.qoidabuzarlik - a.qoidabuzarlik || a.nomi.localeCompare(b.nomi))
  const jami = manbalar.reduce((s, m) => s + m.tekshirilgan, 0)

  return (
    <div className="space-y-4">
      <p className="text-sm text-slate-600">
        30 kunda <span className="font-semibold text-slate-900">{son(jami)}</span> ta material tekshirildi. Qoidabuzarligi
        ko'p manbalar yuqorida.
      </p>
      <Card className="overflow-hidden p-0! sm:p-0!">
        <ul className="divide-y divide-slate-100">
          {tartib.map((m) => (
            <li key={m.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3 sm:px-5">
              <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-slate-700">
                <PlatformaIkonka platforma={m.platforma} className="size-5" />
              </span>
              <div className="min-w-0 flex-1 basis-52">
                <div className="font-semibold break-words text-slate-900">{m.nomi}</div>
                <div className="text-sm break-words text-slate-500">
                  {PLATFORMA[m.platforma]}
                  {m.handle && ` · ${m.handle}`} · {tur(m.tur)}
                  {m.auditoriya !== null && ` · ${qisqaSon(m.auditoriya)} obunachi`}
                </div>
              </div>
              <div className="text-sm text-slate-500 tabular-nums">
                {son(m.tekshirilgan)} material · {nisbiyVaqt(m.oxirgi_tekshiruv)}
              </div>
              <div className="ml-auto sm:w-32 sm:text-right">
                {m.qoidabuzarlik > 0 ? (
                  <Link
                    to={`/kuzatuv?manba=${m.id}&holat=hammasi`}
                    className="text-sm font-semibold text-qizil hover:underline"
                  >
                    {m.qoidabuzarlik} qoidabuzarlik →
                  </Link>
                ) : (
                  <span className="text-sm text-slate-400">Qoidabuzarlik yo'q</span>
                )}
              </div>
            </li>
          ))}
        </ul>
      </Card>
      <p className="text-xs text-slate-500">
        Televizor: efir yozuvi kadrlari (OCR) va diktor nutqi bo'yicha tekshiriladi. Instagram,
        TikTok va YouTube: ochiq postlar, story va videolar. Telegram: ochiq kanal sahifasi (t.me/s/).
      </p>
    </div>
  )
}
