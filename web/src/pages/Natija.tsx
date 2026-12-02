// Natija ekrani: daraja, belgilangan matn (yoki rasm, video), topilma kartalari, eslatmalar, dalil.
import { useCallback, useEffect, useState } from 'react'
import { Link, useLocation, useParams } from 'react-router'
import { BelgilanganMatn } from '../components/BelgilanganMatn'
import { DarajaBelgi } from '../components/DarajaBelgi'
import { Iqtiboslar } from '../components/Iqtiboslar'
import { RasmKorinish } from '../components/RasmKorinish'
import { Taxminlar } from '../components/Taxminlar'
import { TopilmaKarta } from '../components/TopilmaKarta'
import { Card, Sarlavha, XatoBlok, Yuklanmoqda } from '../components/ui'
import { VideoKadrlar } from '../components/VideoKadrlar'
import { hisobotOl, htmlManzil, isNamuna, metaOl, pdfManzil, qarorYubor, rasmManzil } from '../lib/api'
import { jarimaBhm, jarimaSom, KIRISH_TURI, LLM_REJIM, sana, son, TIL, vaqt } from '../lib/format'
import type { Meta } from '../lib/mock'
import type { Hisobot, Qaror } from '../lib/types'
import { claudeOqidi } from '../lib/video'

/** Boshqa hisobotga o'tilganda holat yangidan boshlansin: key={id}. */
export function NatijaSahifa() {
  const { id = '' } = useParams()
  const state = useLocation().state as { hisobot?: Hisobot } | null
  const tayyor = state?.hisobot?.id === id ? state.hisobot : null
  return <Natija key={id} id={id} boshlangich={tayyor} />
}

function Natija({ id, boshlangich }: { id: string; boshlangich: Hisobot | null }) {
  const [hisobot, setHisobot] = useState<Hisobot | null>(boshlangich)
  const [xato, setXato] = useState<string | null>(null)
  const [meta, setMeta] = useState<Meta | null>(null)
  const [tanlangan, setTanlangan] = useState<string | null>(null)

  useEffect(() => {
    if (boshlangich) return
    let bekor = false
    hisobotOl(id)
      .then((h) => !bekor && setHisobot(h))
      .catch((e) => !bekor && setXato(e instanceof Error ? e.message : String(e)))
    return () => {
      bekor = true
    }
  }, [id, boshlangich])

  useEffect(() => {
    window.scrollTo(0, 0)
    metaOl().then(setMeta)
  }, [])

  const tanla = useCallback((tid: string) => {
    setTanlangan((eski) => (eski === tid ? null : tid))
    document.getElementById(`topilma-${tid}`)?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
  }, [])

  if (xato)
    return (
      <div className="mx-auto max-w-xl space-y-4 py-10">
        <XatoBlok sarlavha="Hisobotni ochib bo'lmadi">{xato}</XatoBlok>
        <Link to="/tekshirish" className="inline-block font-medium text-brand hover:underline">
          ← Yangi tekshiruv
        </Link>
      </div>
    )
  if (!hisobot) return <Yuklanmoqda />

  const h = hisobot
  const namuna = isNamuna(h.id)
  const kategoriyaNomi = meta?.kategoriyalar.find((k) => k.id === h.kategoriya)?.nomi ?? h.kategoriya
  const kanalTuriNomi = h.kanal_turi ? (meta?.kanal_turlari[h.kanal_turi] ?? h.kanal_turi) : null
  const qarorlar = new Map(h.korib_chiqish.map((k) => [k.topilma, k])) // oxirgi qaror
  const korildi = h.topilmalar.filter((t) => qarorlar.has(t.id)).length
  const rasmBor = Boolean(h.ocr || h.dalil.fayl)
  const claude = claudeOqidi(h)

  async function qarorBer(topilma: string, qaror: Qaror, izoh?: string) {
    setHisobot(await qarorYubor(h, topilma, qaror, izoh))
  }

  return (
    <div className="space-y-5">
      {/* Yuqori panel: orqaga va hisobot tugmalari */}
      <div className="no-print flex flex-wrap items-center justify-between gap-3">
        <Link to="/tekshirish" className="text-sm font-medium text-slate-600 hover:text-slate-900">
          ← Yangi tekshiruv
        </Link>
        <div className="flex items-center gap-2">
          {namuna && <span className="hidden text-xs text-slate-500 sm:inline">Namuna: PDF server bilan ishlaydi</span>}
          <a
            href={namuna ? undefined : htmlManzil(h.id)}
            target="_blank"
            rel="noreferrer"
            aria-disabled={namuna}
            className={`rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-semibold ${
              namuna ? 'pointer-events-none opacity-40' : 'hover:bg-slate-50'
            }`}
          >
            Chop etish
          </a>
          <a
            href={namuna ? undefined : pdfManzil(h.id)}
            aria-disabled={namuna}
            className={`rounded-lg bg-brand px-4 py-2 text-sm font-semibold text-white ${
              namuna ? 'pointer-events-none opacity-40' : 'hover:bg-brand-hover'
            }`}
          >
            PDF yuklab olish
          </a>
        </div>
      </div>

      {/* Daraja, kategoriya, jami jarima */}
      <Card className="flex flex-wrap items-center gap-x-8 gap-y-5">
        <DarajaBelgi daraja={h.daraja} katta />
        <dl className="grid min-w-56 flex-1 grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-sm">
          <dt className="text-slate-500">Kategoriya</dt>
          <dd className="font-medium">{kategoriyaNomi}</dd>
          <dt className="text-slate-500">Topilmalar</dt>
          <dd className="font-medium">
            {h.topilmalar.length} ta
            {h.topilmalar.length > 0 && (
              <span className="font-normal text-slate-500">
                {' '}
                · inspektor ko'rdi: {korildi}/{h.topilmalar.length}
              </span>
            )}
          </dd>
          {h.kanal && (
            <>
              <dt className="text-slate-500">Kanal</dt>
              <dd className="font-medium">
                {h.kanal}
                {kanalTuriNomi && <span className="font-normal text-slate-500"> · {kanalTuriNomi}</span>}
              </dd>
            </>
          )}
        </dl>
        {h.sanksiya && (
          <div className="sm:text-right">
            <div className="text-xs font-semibold tracking-wide text-slate-500 uppercase">Taxminiy jarima</div>
            <div className="text-2xl font-extrabold tabular-nums">{jarimaSom(h.sanksiya)}</div>
            <div className="text-sm text-slate-500">{jarimaBhm(h.sanksiya)} · 47-modda</div>
          </div>
        )}
      </Card>

      <div role="note" className="flex gap-2 rounded-xl border border-slate-200 bg-slate-100 px-4 py-2.5 text-sm text-slate-700">
        <span aria-hidden>⚖️</span>
        {h.ogohlantirish}
      </div>

      {h.reklama_ehtimoli !== 'reklama' && (
        <div role="alert" className="rounded-xl border border-sariq/50 bg-sariq-bg px-4 py-3 text-sm text-slate-800">
          <span className="font-semibold">
            {h.reklama_ehtimoli === 'reklama_emas' ? "Bu reklamaga o'xshamaydi." : 'Reklama ekani noaniq.'}
          </span>{' '}
          Inspektor materiali bo'lgani uchun baribir tekshirildi.
          {h.reklama_ehtimoli_sabab.length > 0 && (
            <span className="text-slate-600"> Sabab: {h.reklama_ehtimoli_sabab.join('; ')}</span>
          )}
        </div>
      )}

      {(h.rejim.zaxira_sababi || h.rejim.llm_xato) && (
        <div className="rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-sm text-slate-600">
          LLM ishlamadi, natija faqat qoidalar asosida: {h.rejim.zaxira_sababi ?? h.rejim.llm_xato}
        </div>
      )}

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        {/* Chap ustun: reklamaning o'zi */}
        <div className="space-y-5 lg:sticky lg:top-20 lg:self-start">
          <Card>
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <Sarlavha>{KIRISH_TURI[h.kirish_turi] ?? h.kirish_turi}</Sarlavha>
              {claude && (
                <span className="rounded-full bg-violet-100 px-2.5 py-0.5 text-xs font-semibold text-violet-800">
                  Matnni Claude o'qidi
                </span>
              )}
            </div>

            {h.video && (
              <div className="mb-5">
                <VideoKadrlar hisobot={h} tanlangan={tanlangan} tanla={tanla} />
              </div>
            )}
            {rasmBor && !h.video && (
              <div className="mb-5">
                <RasmKorinish hisobot={h} src={rasmManzil(h.id)} tanlangan={tanlangan} tanla={tanla} />
              </div>
            )}

            {(rasmBor || h.video) && <Sarlavha className="mb-2">Tahlil qilingan matn</Sarlavha>}
            {h.matn.trim() ? (
              <BelgilanganMatn hisobot={h} tanlangan={tanlangan} tanla={tanla} />
            ) : (
              <p className="text-sm text-slate-500">Matn topilmadi.</p>
            )}
            {h.aralash_alifbo_sozlar.length > 0 && (
              <p className="mt-3 text-sm text-slate-600">
                Lotin va kirill harflari aralash so'zlar: {h.aralash_alifbo_sozlar.join(', ')}
              </p>
            )}
            <Legend />
          </Card>
        </div>

        {/* O'ng ustun: topilmalar va eslatmalar */}
        <div className="space-y-4">
          {h.topilmalar.length === 0 ? (
            <div className="rounded-2xl border border-yashil/40 bg-yashil-bg p-6 text-yashil">
              <p className="font-semibold">Qoidabuzarlik topilmadi</p>
              <p className="mt-1 text-sm">Qonundagi 32 ta qoida bo'yicha belgi aniqlanmadi.</p>
            </div>
          ) : (
            h.topilmalar.map((t) => (
              <TopilmaKarta
                key={t.id}
                topilma={t}
                qaror={qarorlar.get(t.id)}
                tanlangan={tanlangan === t.id}
                tanla={() => setTanlangan(t.id)}
                qarorBer={(q, iz) => qarorBer(t.id, q, iz)}
              />
            ))
          )}

          <Taxminlar taxminlar={h.taxminlar} />

          {h.eslatmalar.length > 0 && (
            <div className="space-y-4 rounded-2xl border border-slate-200 bg-slate-100 p-5">
              <Sarlavha>Eslatmalar · topilma emas, inspektor e'tiboriga</Sarlavha>
              {h.eslatmalar.map((e) => (
                <div key={e.id} id={`topilma-${e.id}`} className="scroll-mt-24 space-y-2">
                  <h3 className="font-semibold text-slate-800">{e.nomi}</h3>
                  <p className="text-sm leading-relaxed text-slate-700">{e.matn}</p>
                  <Iqtiboslar iqtiboslar={e.iqtiboslar} />
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Dalil va tahlil ma'lumoti */}
      <Card>
        <Sarlavha className="mb-3">Dalil va tahlil</Sarlavha>
        <dl className="grid grid-cols-1 gap-x-6 gap-y-2 text-sm sm:grid-cols-[auto_1fr]">
          <dt className="text-slate-500">Sana</dt>
          <dd>
            {sana(h.sana)} <span className="text-slate-500">({h.sana_manbasi})</span>
          </dd>
          <dt className="text-slate-500">Kanal</dt>
          <dd>
            {h.kanal ?? '—'}
            {kanalTuriNomi && <span className="text-slate-500"> · {kanalTuriNomi}</span>}
          </dd>
          {h.dalil.havola && (
            <>
              <dt className="text-slate-500">Manba</dt>
              <dd>
                <a href={h.dalil.havola} target="_blank" rel="noreferrer noopener" className="break-all text-brand underline">
                  {h.dalil.havola}
                </a>
                {h.dalil.post_sanasi && <span className="text-slate-500"> · post: {vaqt(h.dalil.post_sanasi)}</span>}
                {h.dalil.korishlar !== undefined && h.dalil.korishlar !== null && (
                  <span className="text-slate-500">
                    {' '}
                    · {typeof h.dalil.korishlar === 'number' ? son(h.dalil.korishlar) : h.dalil.korishlar} ko'rish
                  </span>
                )}
              </dd>
            </>
          )}
          <dt className="text-slate-500">SHA-256</dt>
          <dd className="font-mono text-xs break-all">{h.dalil.sha256}</dd>
          <dt className="text-slate-500">Dalil olingan</dt>
          <dd>{vaqt(h.dalil.olingan_vaqt)}</dd>
          <dt className="text-slate-500">Tahlil</dt>
          <dd>
            {vaqt(h.yaratilgan)} · {Math.round(h.vaqt_ms)} ms · til: {TIL[h.til] ?? h.til} · rejim:{' '}
            {h.rejim.provayder ?? LLM_REJIM[h.rejim.llm] ?? h.rejim.llm}
            {h.rejim.model && <span className="text-slate-500"> (kategoriya: {h.rejim.model})</span>}
          </dd>
          {(h.matn_manbasi || h.rejim.chetga_chiqdi !== undefined) && (
            <>
              <dt className="text-slate-500">Ma'lumot</dt>
              <dd>
                {h.matn_manbasi && <>matn manbasi: {h.matn_manbasi} · </>}
                {h.rejim.chetga_chiqdi ? "chet el serveriga yuborildi" : 'kompyuterdan chiqmadi'}
              </dd>
            </>
          )}
          <dt className="text-slate-500">Hisobot ID</dt>
          <dd className="font-mono text-xs">{h.id}</dd>
        </dl>
        <div className="no-print mt-5 border-t border-slate-100 pt-4">
          <Link
            to="/tekshirish"
            className="inline-flex rounded-lg border border-slate-300 bg-white px-4 py-2.5 text-sm font-semibold hover:bg-slate-50"
          >
            Yangi tekshiruv
          </Link>
        </div>
      </Card>
    </div>
  )
}

function Legend() {
  return (
    <div className="mt-4 flex flex-wrap gap-x-4 gap-y-1 border-t border-slate-100 pt-3 text-xs text-slate-500">
      <span>
        <mark className="rounded bg-qizil-mark px-1 underline decoration-qizil decoration-2">QIZIL</mark> taqiq
      </span>
      <span>
        <mark className="rounded bg-sariq-mark px-1 underline decoration-sariq decoration-2">SARIQ</mark> shubhali
      </span>
      <span>
        <span className="underline decoration-slate-500 decoration-dashed decoration-2 underline-offset-4">punktir</span> qoida
        nega qo'llandi
      </span>
      <span>
        <mark className="rounded bg-slate-200 px-1">kulrang</mark> eslatma
      </span>
    </div>
  )
}
