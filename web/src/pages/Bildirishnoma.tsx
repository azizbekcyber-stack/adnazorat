// Bitta bildirishnoma: qayerdan keldi, qaysi moddalarga zid, dalil va manbaga havolalar, inspektor qarori.
import { useEffect, useState, type ReactNode } from 'react'
import { Taxminlar } from '../components/Taxminlar'
import { Link, useParams } from 'react-router'
import { BelgilanganMatn } from '../components/BelgilanganMatn'
import { DarajaBelgi, DarajaIkonka } from '../components/DarajaBelgi'
import { IqtibosBlok } from '../components/Iqtiboslar'
import { Kreativ } from '../components/Kreativ'
import { PlatformaIkonka } from '../components/Platforma'
import { TurBelgisi, TurSababi, TurTugmalari } from '../components/PostTuri'
import { Card, INPUT, Sarlavha, Tugma, XatoBlok, Yuklanmoqda } from '../components/ui'
import { metaOl, pdfManzil } from '../lib/api'
import { DARAJA_KLASS } from '../lib/daraja'
import { davomiylik, jarimaBhm, jarimaSom, nisbiyVaqt, qisqaSon, son, vaqt } from '../lib/format'
import {
  B_HOLAT,
  B_HOLAT_KLASS,
  bildirishnomaOl,
  bildirishnomaYangila,
  MATERIAL,
  PLATFORMA,
  rasmShakli,
  sarlavha,
  tartibla,
  type Bildirishnoma as B,
  type BHolat,
} from '../lib/kuzatuv'
import type { Meta } from '../lib/mock'
import type { Topilma } from '../lib/types'

export function Bildirishnoma() {
  const { id = '' } = useParams()
  return <Sahifa key={id} id={id} />
}

function Sahifa({ id }: { id: string }) {
  const [b, setB] = useState<B | null | undefined>(undefined)
  const [namuna, setNamuna] = useState(false)
  const [xato, setXato] = useState<string | null>(null)
  const [tanlangan, setTanlangan] = useState<string | null>(null)
  const [meta, setMeta] = useState<Meta | null>(null)

  useEffect(() => {
    let bekor = false
    metaOl().then((m) => !bekor && setMeta(m))
    bildirishnomaOl(id)
      .then(async (r) => {
        if (bekor) return
        setNamuna(r.namuna)
        // Ochilishi bilan o'qilgan bo'ladi.
        if (r.data && !r.data.oqilgan) {
          const yangi = await bildirishnomaYangila(r.data, { oqilgan: true }, r.namuna).catch(() => r.data)
          if (!bekor) setB(yangi)
        } else setB(r.data)
      })
      .catch((e) => !bekor && setXato(e instanceof Error ? e.message : String(e)))
    return () => {
      bekor = true
    }
  }, [id])

  if (xato) return <XatoBlok>{xato}</XatoBlok>
  if (b === undefined) return <Yuklanmoqda />
  if (b === null)
    return (
      <div className="space-y-4 py-10 text-center">
        <p className="text-slate-600">Bildirishnoma topilmadi.</p>
        <Link to="/kuzatuv" className="font-medium text-brand hover:underline">
          ← Bildirishnomalarga qaytish
        </Link>
      </div>
    )

  const h = b.hisobot
  const tanla = (t: string) => {
    setTanlangan((x) => (x === t ? null : t))
    document.getElementById(`buzilish-${t}`)?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
  }
  const moddalar = [...new Set(h.topilmalar.flatMap((t) => t.moddalar))].sort((x, y) => x - y)

  return (
    <div className="space-y-5">
      <Link to="/kuzatuv" className="inline-flex items-center gap-1 text-sm font-medium text-slate-600 hover:text-slate-900">
        ← Bildirishnomalar
      </Link>

      {/* Sarlavha: nima, qayerda, qachon */}
      <header className={`rounded-2xl border border-l-8 bg-white p-5 shadow-sm sm:p-6 ${DARAJA_KLASS[h.daraja].chegara}`}>
        <div className="flex flex-wrap items-center gap-2">
          <DarajaBelgi daraja={h.daraja} />
          <span className={`rounded px-2 py-0.5 text-xs font-semibold ${B_HOLAT_KLASS[b.holat]}`}>{B_HOLAT[b.holat]}</span>
          {b.takroriy > 0 && (
            <span className="rounded bg-sariq-bg px-2 py-0.5 text-xs font-semibold text-sariq">
              Takroriy: 30 kunda {b.takroriy + 1}-marta
            </span>
          )}
        </div>
        <h1 className="mt-3 text-xl leading-snug font-bold tracking-tight sm:text-2xl">{sarlavha(h)}</h1>
        {/* ajratuvchi "·" faqat sm dan: telefonda qator boshiga tushmasin */}
        <p className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-slate-600 sm:gap-x-2">
          <span className="inline-flex items-center gap-1.5 font-medium text-slate-800">
            <PlatformaIkonka platforma={b.manba.platforma} />
            {b.manba.nomi}
          </span>
          <span className="sm:before:mr-2 sm:before:content-['·']">{MATERIAL[b.material.tur]}</span>
          <span className="sm:before:mr-2 sm:before:content-['·']">{nisbiyVaqt(b.yaratilgan)} aniqlandi</span>
          {b.tahlil_rejimi && <span className="sm:before:mr-2 sm:before:content-['·']">tahlil: {b.tahlil_rejimi}</span>}
          {b.demo && (
            <span className="rounded bg-violet-700 px-1.5 py-0.5 text-xs font-bold tracking-wide text-white">
              DEMO: namunaviy manba, haqiqiy qoidabuzarlik emas
            </span>
          )}
        </p>
        {b.tasnif && <TasnifBlok b={b} namuna={namuna} setB={setB} />}
        <Qaror b={b} namuna={namuna} setB={setB} />
      </header>

      <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-12">
        {/* Reklamaning o'zi: platformadagi ko'rinishiga yaqin */}
        <aside className="min-w-0 lg:sticky lg:top-20 lg:col-span-5">
          <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
            <div className="flex items-center gap-3 px-4 py-3">
              <span className="flex size-9 shrink-0 items-center justify-center rounded-full bg-slate-100 text-slate-700">
                <PlatformaIkonka platforma={b.manba.platforma} className="size-5" />
              </span>
              <div className="min-w-0 flex-1">
                <div className="truncate text-sm font-semibold">{b.manba.nomi}</div>
                <div className="truncate text-xs text-slate-500">{b.manba.handle ?? PLATFORMA[b.manba.platforma]}</div>
              </div>
              <span className="shrink-0 text-xs text-slate-500">
                {b.material.efir ? `Efir ${b.material.efir}` : vaqt(b.yaratilgan)}
              </span>
            </div>
            {b.material.rasm && (
              <Kreativ
                material={b.material}
                platforma={b.manba.platforma}
                matn={h.matn}
                katta
                className={{ yotiq: 'aspect-video', keng: 'aspect-[12/5]', tik: 'h-[26rem]', kvadrat: 'h-[26rem]' }[rasmShakli(b.material)]}
              />
            )}
            <div className="flex flex-wrap gap-x-2 gap-y-1 border-b border-slate-100 px-4 py-2.5 text-sm text-slate-600">
              <span className="font-medium text-slate-800">{MATERIAL[b.material.tur]}</span>
              {b.material.davomiylik_s !== undefined && <span>· {davomiylik(b.material.davomiylik_s)}</span>}
              {b.material.boshlanish_s !== undefined && <span>· reklama {davomiylik(b.material.boshlanish_s)} dan</span>}
              {b.material.korishlar != null && <span>· {son(b.material.korishlar)} ko'rish</span>}
              {b.material.video_qolda && (
                <span className="font-semibold text-amber-700">
                  · Video API'dan olinmadi: faqat matn va muqova tekshirildi, videoni qo'lda yuklang (Tekshirish → Video)
                </span>
              )}
              {b.material.yuklash_xatosi && (
                <span className="text-amber-700" title={b.material.yuklash_xatosi}>
                  · Yuklash xatosi: {b.material.yuklash_xatosi}
                </span>
              )}
            </div>
            <div className="px-4 py-4">
              <div className="mb-2 text-xs text-slate-500">{h.matn_manbasi ?? 'Reklama matni'}</div>
              <BelgilanganMatn hisobot={h} tanlangan={tanlangan} tanla={tanla} />
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 bg-slate-50/60 px-4 py-3 text-sm">
              {b.material.havola ? (
                <a href={b.material.havola} target="_blank" rel="noreferrer noopener" className="font-medium text-brand hover:underline">
                  Asl materialni ochish ↗
                </a>
              ) : (
                <span className="text-slate-600">Efir yozuvi tizim arxivida</span>
              )}
              <span className="text-xs text-slate-500">Belgilangan joyni bosing</span>
            </div>
          </section>
        </aside>

        <div className="min-w-0 space-y-5 lg:col-span-7">
          <Card>
            <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
              <Sarlavha>Qonunning qaysi talablariga zid ({h.topilmalar.length})</Sarlavha>
              {h.sanksiya && (
                <span className="text-sm text-slate-500">
                  Taxminiy jarima: <span className="font-bold text-slate-900">{jarimaSom(h.sanksiya)}</span> ({jarimaBhm(h.sanksiya)})
                </span>
              )}
            </div>
            <ul className="space-y-3">
              {tartibla(h).map((t) => (
                <Buzilish key={t.id} t={t} tanlangan={tanlangan === t.id} tanla={() => tanla(t.id)} />
              ))}
            </ul>
            <div className="mt-4">
              <Taxminlar taxminlar={h.taxminlar} />
            </div>
          </Card>

          <div className="grid grid-cols-1 gap-5 sm:grid-cols-2">
            <Card>
              <Sarlavha className="mb-3">Manba</Sarlavha>
              <dl className="space-y-2 text-sm">
                <Qator k="Platforma">{PLATFORMA[b.manba.platforma]}</Qator>
                <Qator k="Turi">{meta?.kanal_turlari[b.manba.tur] ?? b.manba.tur}</Qator>
                {b.manba.auditoriya !== null && <Qator k="Auditoriya">{qisqaSon(b.manba.auditoriya)} obunachi</Qator>}
                <Qator k="30 kunda">
                  {b.manba.qoidabuzarlik > 0 ? (
                    <Link to={`/kuzatuv?manba=${b.manba.id}&holat=hammasi`} className="font-medium text-qizil hover:underline">
                      {b.manba.qoidabuzarlik} ta qoidabuzarlik →
                    </Link>
                  ) : (
                    "qoidabuzarlik yo'q"
                  )}
                </Qator>
              </dl>
              {b.manba.havola && (
                <a href={b.manba.havola} target="_blank" rel="noreferrer noopener" className="mt-4 block text-sm font-medium text-brand hover:underline">
                  Manba sahifasini ochish ↗
                </a>
              )}
            </Card>

            <Card>
              <Sarlavha className="mb-3">Hujjatlar va dalil</Sarlavha>
              <ul className="space-y-2 text-sm">
                <li>
                  <Link to={`/natija/${h.id}`} className="font-medium text-brand hover:underline">
                    To'liq tahlil hisoboti →
                  </Link>
                </li>
                {!namuna && (
                  <li>
                    <a href={pdfManzil(h.id)} target="_blank" rel="noreferrer" className="font-medium text-brand hover:underline">
                      PDF hisobot ↗
                    </a>
                  </li>
                )}
                <li className="flex flex-wrap gap-x-3 gap-y-1">
                  <span className="text-slate-500">Qonun:</span>
                  {moddalar.map((m) => (
                    <Link key={m} to={`/qonun/${m}`} className="font-medium text-brand hover:underline">
                      {m}-modda
                    </Link>
                  ))}
                </li>
              </ul>
              <div className="mt-4 border-t border-slate-100 pt-3 text-xs text-slate-500">
                <div>Nusxa olingan: {vaqt(h.dalil.olingan_vaqt)}</div>
                <div className="mt-0.5 break-all" title="Material o'zgartirilmaganini isbotlaydi">
                  SHA-256: <span className="font-mono">{h.dalil.sha256}</span>
                </div>
              </div>
            </Card>
          </div>
        </div>
      </div>
    </div>
  )
}

function Qator({ k, children }: { k: string; children: ReactNode }) {
  return (
    <div className="flex justify-between gap-3">
      <dt className="text-slate-500">{k}</dt>
      <dd className="text-right font-medium text-slate-800">{children}</dd>
    </div>
  )
}

/** Bitta qoidabuzarlik: nima topildi, qonundagi so'zlar, qisqa tavsiya. */
function Buzilish({ t, tanlangan, tanla }: { t: Topilma; tanlangan: boolean; tanla: () => void }) {
  const k = DARAJA_KLASS[t.daraja]
  const [hammasi, setHammasi] = useState(false)
  const iqtiboslar = hammasi ? t.iqtiboslar : t.iqtiboslar.slice(0, 1)
  return (
    <li
      id={`buzilish-${t.id}`}
      onClick={tanla}
      className={`scroll-mt-24 rounded-xl border p-4 transition ${tanlangan ? 'border-slate-900/50 ring-2 ring-slate-900/30' : 'border-slate-200'}`}
    >
      <div className="flex items-start gap-2.5">
        <DarajaIkonka daraja={t.daraja} className={`mt-0.5 size-5 shrink-0 ${k.matn}`} />
        <div className="min-w-0 flex-1">
          <h3 className="leading-snug font-semibold">{t.nomi}</h3>
          <div className="mt-0.5 text-sm text-slate-500">{t.moddalar.map((m) => `${m}-modda`).join(', ')}</div>
        </div>
      </div>

      <div className="mt-3 space-y-3 sm:pl-7.5">
        {t.tur === 'match' && t.parchalar.length > 0 && (
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span className="text-slate-500">Reklamada:</span>
            {t.parchalar.map((p, i) => (
              <mark key={i} className={`rounded px-1.5 py-0.5 text-slate-900 ${k.mark}`}>
                {p.matn}
              </mark>
            ))}
          </div>
        )}
        {t.tur === 'missing' && (
          <div className={`rounded-lg px-3 py-2 text-sm ${k.fon}`}>
            <span className="font-semibold">Yetishmaydi:</span> {t.yetishmaydi.join(', ')}
          </div>
        )}
        {iqtiboslar.map((q, i) => (
          <IqtibosBlok key={i} iqtibos={q} />
        ))}
        {t.iqtiboslar.length > 1 && (
          <button
            type="button"
            onClick={(e) => (e.stopPropagation(), setHammasi(!hammasi))}
            className="text-sm font-medium text-brand hover:underline"
          >
            {hammasi ? 'Kamroq' : `Yana ${t.iqtiboslar.length - 1} ta iqtibos`}
          </button>
        )}
        {t.tavsiya && (
          <p className="text-sm text-slate-600">
            <span className="font-semibold text-slate-700">Nima qilish kerak:</span> {t.tavsiya}
          </p>
        )}
      </div>
    </li>
  )
}

/** Inspektor qarori: ko'rib chiqishga olish, tasdiqlash yoki asossiz deb topish. */
/** Post tasnifi: tur, sabab, dalil iqtiboslari, belgilar; inspektor turini o'zgartira oladi. */
function TasnifBlok({ b, namuna, setB }: { b: B; namuna: boolean; setB: (b: B) => void }) {
  const t = b.tasnif!
  return (
    <div className="mt-4 space-y-2 rounded-xl border border-slate-200 bg-slate-50 px-4 py-3">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="text-xs font-semibold tracking-wide text-slate-500 uppercase">Post turi</span>
        <TurBelgisi tasnif={t} />
        <span className="text-xs text-slate-500">
          {t.manba === 'llm' ? 'LLM tasnifi' : 'qoidalar'} · ishonch {Math.round((t.ishonch ?? 0) * 100)}%
          {t.belgi_bor ? ' · reklama belgisi bor' : ' · reklama belgisi yo\'q'}
        </span>
      </div>
      <TurSababi tasnif={t} className="text-sm!" />
      {t.dalil.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {t.dalil.map((d) => (
            <mark key={d} className="rounded bg-sariq-mark px-1.5 py-0.5 text-xs text-slate-900">«{d}»</mark>
          ))}
        </div>
      )}
      {!!t.belgilar?.length && (
        <p className="text-xs text-slate-500">
          Belgilar: {t.belgilar.map((x) => `${x.belgi} «${x.iqtibos}»`).join(' · ')}
        </p>
      )}
      {b.kanal && b.post_id && (
        <TurTugmalari
          tasnif={t}
          post={{ platforma: b.manba.platforma, kanal: b.kanal, post_id: b.post_id }}
          namuna={namuna}
          onOzgardi={(tur) => setB({ ...b, tasnif: { ...t, inspektor_turi: tur } })}
        />
      )}
    </div>
  )
}

function Qaror({ b, namuna, setB }: { b: B; namuna: boolean; setB: (b: B) => void }) {
  const [izoh, setIzoh] = useState(b.izoh ?? '')
  const [yuborilmoqda, setYuborilmoqda] = useState<BHolat | null>(null)
  const [xato, setXato] = useState<string | null>(null)
  const yopiq = b.holat === 'tasdiqlangan' || b.holat === 'rad_etilgan'

  async function ozgartir(holat: BHolat) {
    setYuborilmoqda(holat)
    setXato(null)
    try {
      setB(await bildirishnomaYangila(b, { holat, izoh: izoh.trim() || null }, namuna))
    } catch (e) {
      setXato(e instanceof Error ? e.message : String(e))
    } finally {
      setYuborilmoqda(null)
    }
  }

  if (yopiq)
    return (
      <div className="no-print mt-5 flex flex-wrap items-center gap-3 border-t border-slate-100 pt-4 text-sm">
        <span className="text-slate-600">
          {b.holat === 'tasdiqlangan' ? 'Inspektor qoidabuzarlikni tasdiqlagan.' : 'Inspektor asossiz deb topgan.'}
          {b.izoh && <span className="text-slate-500"> Izoh: {b.izoh}</span>}
        </span>
        <Tugma tur="oddiy" className="ml-auto" yuklanmoqda={yuborilmoqda === 'korilmoqda'} onClick={() => ozgartir('korilmoqda')}>
          Qayta ochish
        </Tugma>
      </div>
    )

  return (
    <div className="no-print mt-5 border-t border-slate-100 pt-4">
      <div className="flex flex-wrap items-center gap-2">
        <input
          value={izoh}
          onChange={(e) => setIzoh(e.target.value)}
          placeholder="Izoh (ixtiyoriy)"
          className={`${INPUT} min-w-48 grow basis-full sm:basis-0`}
        />
        {b.holat === 'yangi' && (
          <Tugma tur="ikkinchi" className="grow sm:grow-0" yuklanmoqda={yuborilmoqda === 'korilmoqda'} onClick={() => ozgartir('korilmoqda')}>
            Ko'rib chiqishga olish
          </Tugma>
        )}
        <Tugma className="grow sm:grow-0" yuklanmoqda={yuborilmoqda === 'tasdiqlangan'} onClick={() => ozgartir('tasdiqlangan')}>
          ✓ Qoidabuzarlikni tasdiqlash
        </Tugma>
        <Tugma tur="ikkinchi" className="grow sm:grow-0" yuklanmoqda={yuborilmoqda === 'rad_etilgan'} onClick={() => ozgartir('rad_etilgan')}>
          ✕ Asossiz
        </Tugma>
      </div>
      {xato && <p className="mt-2 text-sm text-qizil">{xato}</p>}
    </div>
  )
}
