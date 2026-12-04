// Natija ekrani: daraja, belgilangan matn (yoki rasm, video), topilma kartalari, eslatmalar, dalil.
import { VideoNotChecked } from '../components/VideoNotChecked'
import { CreativeBadge } from '../components/CreativeBadge'
import { useCallback, useEffect, useState } from 'react'
import { Link, useLocation, useParams } from 'react-router'
import { HighlightedText } from '../components/HighlightedText'
import { SeverityBadge } from '../components/SeverityBadge'
import { NativeBadge, NativeSignals } from '../components/NativeSignals'
import { Quotes } from '../components/Quotes'
import { ImageView } from '../components/ImageView'
import { UnverifiedGuesses } from '../components/UnverifiedGuesses'
import { FindingCard } from '../components/FindingCard'
import { Card, SectionTitle, ErrorBlock, Loading } from '../components/ui'
import { VideoFrames } from '../components/VideoFrames'
import { getReport, htmlUrl, isSample, getMeta, pdfUrl, submitDecision, imageUrl } from '../lib/api'
import { fineBhm, fineSom, INPUT_KIND, LLM_MODE, date, num, LANGUAGE, time } from '../lib/format'
import type { Meta } from '../lib/metaFallback'
import type { Report, Decision } from '../lib/types'
import { claudeRead } from '../lib/video'

/** Boshqa hisobotga o'tilganda holat yangidan boshlansin: key={id}. */
export function ResultPage() {
  const { id = '' } = useParams()
  const state = useLocation().state as { report?: Report } | null
  const ready = state?.report?.id === id ? state.report : null
  return <ResultView key={id} id={id} initial={ready} />
}

function ResultView({ id, initial }: { id: string; initial: Report | null }) {
  const [report, setReport] = useState<Report | null>(initial)
  const [error, setError] = useState<string | null>(null)
  const [meta, setMeta] = useState<Meta | null>(null)
  const [selected, setSelected] = useState<string | null>(null)

  useEffect(() => {
    if (initial) return
    let cancelled = false
    getReport(id)
      .then((h) => !cancelled && setReport(h))
      .catch((e) => !cancelled && setError(e instanceof Error ? e.message : String(e)))
    return () => {
      cancelled = true
    }
  }, [id, initial])

  useEffect(() => {
    window.scrollTo(0, 0)
    getMeta().then(setMeta)
  }, [])

  const select = useCallback((findingId: string) => {
    setSelected((old) => (old === findingId ? null : findingId))
    document.getElementById(`topilma-${findingId}`)?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
  }, [])

  if (error)
    return (
      <div className="mx-auto max-w-xl space-y-4 py-10">
        <ErrorBlock title="Hisobotni ochib bo'lmadi">{error}</ErrorBlock>
        <Link to="/tekshirish" className="inline-block font-medium text-brand hover:underline">
          ← Yangi tekshiruv
        </Link>
      </div>
    )
  if (!report) return <Loading />

  const h = report
  const sample = isSample(h.id)
  const categoryName = meta?.kategoriyalar.find((k) => k.id === h.kategoriya)?.nomi ?? h.kategoriya
  const channelKindName = h.kanal_turi ? (meta?.kanal_turlari[h.kanal_turi] ?? h.kanal_turi) : null
  const decisions = new Map(h.korib_chiqish.map((k) => [k.topilma, k])) // oxirgi qaror
  const seen = h.topilmalar.filter((t) => decisions.has(t.id)).length
  const hasImage = Boolean(h.ocr || h.dalil.fayl)
  const claude = claudeRead(h)

  async function decide(finding: string, decision: Decision, note?: string) {
    setReport(await submitDecision(h, finding, decision, note))
  }

  return (
    <div className="space-y-5">
      {/* Yuqori panel: orqaga va hisobot tugmalari */}
      <div className="no-print flex flex-wrap items-center justify-between gap-3">
        <Link to="/tekshirish" className="text-sm font-medium text-slate-600 hover:text-slate-900">
          ← Yangi tekshiruv
        </Link>
        <div className="flex items-center gap-2">
          {sample && <span className="hidden text-xs text-slate-500 sm:inline">Namuna: PDF server bilan ishlaydi</span>}
          <a
            href={sample ? undefined : htmlUrl(h.id)}
            target="_blank"
            rel="noreferrer"
            aria-disabled={sample}
            className={`rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-semibold ${
              sample ? 'pointer-events-none opacity-40' : 'hover:bg-slate-50'
            }`}
          >
            Chop etish
          </a>
          <a
            href={sample ? undefined : pdfUrl(h.id)}
            aria-disabled={sample}
            className={`rounded-lg bg-brand px-4 py-2 text-sm font-semibold text-white ${
              sample ? 'pointer-events-none opacity-40' : 'hover:bg-brand-hover'
            }`}
          >
            PDF yuklab olish
          </a>
        </div>
      </div>

      <VideoNotChecked h={h} />

      {/* Daraja, kategoriya, jami jarima */}
      <Card className="flex flex-wrap items-center gap-x-8 gap-y-5">
        {h.yashirin_reklama?.xulosa && h.daraja === 'YASHIL' ? <NativeBadge /> : <SeverityBadge severity={h.daraja} large />}
        <dl className="grid min-w-56 flex-1 grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-sm">
          <dt className="text-slate-500">Kategoriya</dt>
          <dd className="font-medium">{categoryName}</dd>
          <dt className="text-slate-500">Topilmalar</dt>
          <dd className="font-medium">
            {h.topilmalar.length} ta
            {h.topilmalar.length > 0 && (
              <span className="font-normal text-slate-500">
                {' '}
                · inspektor ko'rdi: {seen}/{h.topilmalar.length}
              </span>
            )}
          </dd>
          {h.kanal && (
            <>
              <dt className="text-slate-500">Kanal</dt>
              <dd className="font-medium">
                {h.kanal}
                {channelKindName && <span className="font-normal text-slate-500"> · {channelKindName}</span>}
              </dd>
            </>
          )}
        </dl>
        {h.sanksiya && (
          <div className="sm:text-right">
            <div className="text-xs font-semibold tracking-wide text-slate-500 uppercase">Taxminiy jarima</div>
            <div className="text-2xl font-extrabold tabular-nums">{fineSom(h.sanksiya)}</div>
            <div className="text-sm text-slate-500">{fineBhm(h.sanksiya)} · 47-modda</div>
          </div>
        )}
      </Card>

      <div role="note" className="flex gap-2 rounded-xl border border-slate-200 bg-slate-100 px-4 py-2.5 text-sm text-slate-700">
        <span aria-hidden>⚖️</span>
        {h.ogohlantirish}
      </div>

      {h.reklama_ehtimoli !== 'reklama' && h.reklama_ehtimoli !== 'yashirin_reklama_ehtimoli' && (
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
              <SectionTitle>{INPUT_KIND[h.kirish_turi] ?? h.kirish_turi}</SectionTitle>
              {claude && (
                <span className="rounded-full bg-violet-100 px-2.5 py-0.5 text-xs font-semibold text-violet-800">
                  Matnni Claude o'qidi
                </span>
              )}
            </div>

            {h.video && (
              <div className="mb-5">
                <VideoFrames report={h} selected={selected} select={select} />
              </div>
            )}
            {hasImage && !h.video && (
              <div className="mb-5">
                <ImageView report={h} src={imageUrl(h.id)} selected={selected} select={select} />
              </div>
            )}

            {(hasImage || h.video) && <SectionTitle className="mb-2">Tahlil qilingan matn</SectionTitle>}
            {h.matn.trim() ? (
              <HighlightedText report={h} selected={selected} select={select} />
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
          <CreativeBadge k={h.kreativ} />
          {h.yashirin_reklama?.xulosa && <NativeSignals n={h.yashirin_reklama} />}
          {h.topilmalar.length === 0 && h.yashirin_reklama?.xulosa ? (
            <p className="text-sm text-slate-500">Mahsulotga oid boshqa qoida buzilishi belgisi topilmadi.</p>
          ) : h.topilmalar.length === 0 ? (
            <div className="rounded-2xl border border-yashil/40 bg-yashil-bg p-6 text-yashil">
              <p className="font-semibold">Qoida buzilishi belgisi topilmadi</p>
              <p className="mt-1 text-sm">Qonundagi 32 ta qoida bo'yicha belgi aniqlanmadi.</p>
            </div>
          ) : (
            h.topilmalar.map((t) => (
              <FindingCard
                key={t.id}
                finding={t}
                decision={decisions.get(t.id)}
                selected={selected === t.id}
                select={() => setSelected(t.id)}
                decide={(d, note) => decide(t.id, d, note)}
              />
            ))
          )}

          <UnverifiedGuesses guesses={h.taxminlar} />

          {h.eslatmalar.length > 0 && (
            <div className="space-y-4 rounded-2xl border border-slate-200 bg-slate-100 p-5">
              <SectionTitle>Eslatmalar · topilma emas, inspektor e'tiboriga</SectionTitle>
              {h.eslatmalar.map((e, i) => (
                <div key={`${e.id}-${i}`} id={`topilma-${e.id}`} className="scroll-mt-24 space-y-2">
                  <h3 className="font-semibold text-slate-800">{e.nomi}</h3>
                  <p className="text-sm leading-relaxed text-slate-700">{e.matn}</p>
                  <Quotes quotes={e.iqtiboslar} />
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Dalil va tahlil ma'lumoti */}
      <Card>
        <SectionTitle className="mb-3">Dalil va tahlil</SectionTitle>
        <dl className="grid grid-cols-1 gap-x-6 gap-y-2 text-sm sm:grid-cols-[auto_1fr]">
          <dt className="text-slate-500">Sana</dt>
          <dd>
            {date(h.sana)} <span className="text-slate-500">({h.sana_manbasi})</span>
          </dd>
          <dt className="text-slate-500">Kanal</dt>
          <dd>
            {h.kanal ?? '—'}
            {channelKindName && <span className="text-slate-500"> · {channelKindName}</span>}
          </dd>
          {h.dalil.havola && (
            <>
              <dt className="text-slate-500">Manba</dt>
              <dd>
                <a href={h.dalil.havola} target="_blank" rel="noreferrer noopener" className="break-all text-brand underline">
                  {h.dalil.havola}
                </a>
                {h.dalil.post_sanasi && <span className="text-slate-500"> · post: {time(h.dalil.post_sanasi)}</span>}
                {h.dalil.korishlar !== undefined && h.dalil.korishlar !== null && (
                  <span className="text-slate-500">
                    {' '}
                    · {typeof h.dalil.korishlar === 'number' ? num(h.dalil.korishlar) : h.dalil.korishlar} ko'rish
                  </span>
                )}
              </dd>
            </>
          )}
          <dt className="text-slate-500">SHA-256</dt>
          <dd className="font-mono text-xs break-all">{h.dalil.sha256}</dd>
          <dt className="text-slate-500">Dalil olingan</dt>
          <dd>{time(h.dalil.olingan_vaqt)}</dd>
          <dt className="text-slate-500">Tahlil</dt>
          <dd>
            {time(h.yaratilgan)} · {Math.round(h.vaqt_ms)} ms · til: {LANGUAGE[h.til] ?? h.til} · rejim:{' '}
            {h.rejim.provayder ?? LLM_MODE[h.rejim.llm] ?? h.rejim.llm}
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
