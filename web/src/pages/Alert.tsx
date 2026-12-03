// Bitta bildirishnoma: qayerdan keldi, qaysi moddalarga zid, dalil va manbaga havolalar, inspektor qarori.
import { CreativeBadge } from '../components/CreativeBadge'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { UnverifiedGuesses } from '../components/UnverifiedGuesses'
import { Link, useParams } from 'react-router'
import { SeverityBadge, SeverityIcon } from '../components/SeverityBadge'
import { QuoteBlock } from '../components/Quotes'
import { Creative } from '../components/Creative'
import { PlatformIcon } from '../components/Platform'
import { KindBadge, KindReason, KindButtons } from '../components/PostKind'
import { Card, INPUT, SectionTitle, Button, ErrorBlock, Loading } from '../components/ui'
import { getMeta, pdfUrl } from '../lib/api'
import { SEVERITY_CLASS } from '../lib/severity'
import { duration, fineBhm, fineSom, relativeTime, shortNumber, num, time } from '../lib/format'
import {
  ALERT_STATUS,
  ALERT_STATUS_CLASS,
  getAlert,
  updateAlert,
  paymentDecision,
  NATIVE,
  NATIVE_TITLE,
  MATERIAL,
  PLATFORM,
  imageShape,
  title,
  rank,
  type Alert as B,
  type AlertStatus,
} from '../lib/monitoring'
import type { Meta } from '../lib/metaFallback'
import type { Finding } from '../lib/types'
import { TextSections } from '../components/TextSections'
import { maskNumbers } from '../lib/mask'
import { SourceCases } from '../components/SourceCases'
import { NativeBadge, NativeSignals } from '../components/NativeSignals'
import { DeletedBadge, EvidenceCard } from '../components/Evidence'
import { ReachLabel } from '../components/Reach'

export function AlertPage() {
  const { id = '' } = useParams()
  return <AlertView key={id} id={id} />
}

function AlertView({ id }: { id: string }) {
  const [b, setB] = useState<B | null | undefined>(undefined)
  const [sample, setSample] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [selected, setSelected] = useState<string | null>(null)
  const [meta, setMeta] = useState<Meta | null>(null)
  const video = useRef<HTMLVideoElement>(null)
  const seek = (s: number) => {
    const v = video.current
    if (!v) return
    v.currentTime = s
    v.play().catch(() => {})
    v.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
  }

  useEffect(() => {
    let cancelled = false
    getMeta().then((m) => !cancelled && setMeta(m))
    getAlert(id)
      .then(async (r) => {
        if (cancelled) return
        setSample(r.namuna)
        // Ochilishi bilan o'qilgan bo'ladi.
        if (r.data && !r.data.oqilgan) {
          const fresh = await updateAlert(r.data, { oqilgan: true }, r.namuna).catch(() => r.data)
          if (!cancelled) setB(fresh)
        } else setB(r.data)
      })
      .catch((e) => !cancelled && setError(e instanceof Error ? e.message : String(e)))
    return () => {
      cancelled = true
    }
  }, [id])

  if (error) return <ErrorBlock>{error}</ErrorBlock>
  if (b === undefined) return <Loading />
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
  const native = b.toifa === NATIVE // yashirin reklama ehtimoli: daraja va jarima yo'q, to'lov fakti kutilmoqda
  const select = (t: string) => {
    setSelected((x) => (x === t ? null : t))
    document.getElementById(`buzilish-${t}`)?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
  }
  const articles = [...new Set(h.topilmalar.flatMap((t) => t.moddalar))].sort((x, y) => x - y)

  return (
    <div className="space-y-5">
      <Link to="/kuzatuv" className="inline-flex items-center gap-1 text-sm font-medium text-slate-600 hover:text-slate-900">
        ← Bildirishnomalar
      </Link>

      {/* Sarlavha: nima, qayerda, qachon */}
      <header
        className={`rounded-2xl border border-l-8 bg-white p-5 shadow-sm sm:p-6 ${native ? 'border-purple-600' : SEVERITY_CLASS[h.daraja].border}`}
      >
        <div className="flex flex-wrap items-center gap-2">
          {native ? <NativeBadge /> : <SeverityBadge severity={h.daraja} />}
          <span className={`rounded px-2 py-0.5 text-xs font-semibold ${ALERT_STATUS_CLASS[b.holat]}`}>{ALERT_STATUS[b.holat]}</span>
          {b.asl_post?.holat === 'ochirilgan' && <DeletedBadge />}
          {b.takroriy > 0 && (
            <span className="rounded bg-sariq-bg px-2 py-0.5 text-xs font-semibold text-sariq">
              Takroriy: 30 kunda {b.takroriy + 1}-marta
            </span>
          )}
        </div>
        <h1 className="mt-3 text-xl leading-snug font-bold tracking-tight sm:text-2xl">{native ? NATIVE_TITLE : title(h)}</h1>
        {/* ajratuvchi "·" faqat sm dan: telefonda qator boshiga tushmasin */}
        <p className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-slate-600 sm:gap-x-2">
          <Link to={`/manba/${b.manba.id}`} className="inline-flex items-center gap-1.5 font-medium text-slate-800 hover:text-brand hover:underline">
            <PlatformIcon platform={b.manba.platforma} />
            {b.manba.nomi}
          </Link>
          <span className="sm:before:mr-2 sm:before:content-['·']">{MATERIAL[b.material.tur]}</span>
          <span className="sm:before:mr-2 sm:before:content-['·']">{relativeTime(b.yaratilgan)} aniqlandi</span>
          {b.tahlil_rejimi && <span className="sm:before:mr-2 sm:before:content-['·']">tahlil: {b.tahlil_rejimi}</span>}
          {b.demo && (
            <span className="rounded bg-violet-700 px-1.5 py-0.5 text-xs font-bold tracking-wide text-white">
              DEMO: namunaviy manba, haqiqiy qoidabuzarlik emas
            </span>
          )}
          {b.ommaviy && (
            <Link to={`/tekshiruv/${b.ommaviy}`} className="rounded bg-slate-800 px-1.5 py-0.5 text-xs font-semibold text-white hover:bg-slate-700">
              Ommaviy tekshiruv #{b.ommaviy}
            </Link>
          )}
        </p>
        {(b.hisobot_tarixi?.length ?? 0) > 1 && (
          <p className="mt-3 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-slate-600">
            <span className="font-semibold text-slate-700">Hisobot tarixi:</span>
            {b.hisobot_tarixi!.map((v, i) => (
              <span key={v.hisobot_id} className="inline-flex items-center gap-2">
                {i > 0 && <span className="text-slate-300">·</span>}
                {v.joriy ? (
                  <span className="rounded bg-slate-900 px-1.5 py-0.5 font-semibold text-white" title="Joriy versiya: shu sahifada">
                    v{v.versiya} ({time(v.sana)}, qoida {v.qoidalar.split(' ')[0]})
                  </span>
                ) : (
                  <Link to={`/natija/${v.hisobot_id}`} className="text-brand hover:underline" title="Eski versiyani ochish">
                    v{v.versiya} ({time(v.sana)}, qoida {v.qoidalar.split(' ')[0]})
                    {v.daraja ? ` · ${v.daraja}` : ''}
                  </Link>
                )}
              </span>
            ))}
          </p>
        )}
        {b.qayta_baholash && (
          <p className="mt-3 rounded-lg bg-slate-100 px-3 py-2 text-xs text-slate-600">
            Qayta baholandi (qoida {b.qayta_baholash.versiya}): {b.qayta_baholash.olib_tashlandi.join(', ')} endi qo'llanmaydi.{' '}
            {b.qayta_baholash.sabab}
          </p>
        )}
        {b.tasnif && <ClassificationBlock b={b} sample={sample} setB={setB} />}
        {native ? <PaymentPanel b={b} setB={setB} /> : <DecisionPanel b={b} sample={sample} setB={setB} />}
      </header>

      <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-12">
        {/* Reklamaning o'zi: platformadagi ko'rinishiga yaqin */}
        <aside className="min-w-0 lg:sticky lg:top-20 lg:col-span-5">
          <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
            <div className="flex items-center gap-3 px-4 py-3">
              <span className="flex size-9 shrink-0 items-center justify-center rounded-full bg-slate-100 text-slate-700">
                <PlatformIcon platform={b.manba.platforma} className="size-5" />
              </span>
              <div className="min-w-0 flex-1">
                <Link to={`/manba/${b.manba.id}`} className="block truncate text-sm font-semibold hover:text-brand hover:underline">
                  {b.manba.nomi}
                </Link>
                <div className="truncate text-xs text-slate-500">{b.manba.handle ?? PLATFORM[b.manba.platforma]}</div>
              </div>
              <span className="shrink-0 text-xs text-slate-500">
                {b.material.efir ? `Efir ${b.material.efir}` : time(b.yaratilgan)}
              </span>
            </div>
            {h.kirish_turi === 'video' && h.dalil.fayl && !sample ? (
              <video
                ref={video}
                controls
                preload="metadata"
                poster={b.material.rasm ?? undefined}
                src={`/api/reports/${encodeURIComponent(h.id)}/video`}
                className="max-h-[26rem] w-full bg-slate-900"
              />
            ) : b.material.rasm && (
              <Creative
                material={b.material}
                platform={b.manba.platforma}
                text={h.matn}
                large
                className={{ yotiq: 'aspect-video', keng: 'aspect-[12/5]', tik: 'h-[26rem]', kvadrat: 'h-[26rem]' }[imageShape(b.material)]}
              />
            )}
            <div className="flex flex-wrap gap-x-2 gap-y-1 border-b border-slate-100 px-4 py-2.5 text-sm text-slate-600">
              <span className="font-medium text-slate-800">{MATERIAL[b.material.tur]}</span>
              {b.material.davomiylik_s !== undefined && <span>· {duration(b.material.davomiylik_s)}</span>}
              {b.material.boshlanish_s !== undefined && <span>· reklama {duration(b.material.boshlanish_s)} dan</span>}
              {b.qamrov?.son != null ? <ReachLabel r={b.qamrov} className="text-slate-600" /> : b.material.korishlar != null && <span>· {num(b.material.korishlar)} ko'rish</span>}
              {b.material.video_qolda && (
                <span className="font-semibold text-amber-700">
                  · Video API'dan olinmadi: faqat matn va muqova tekshirildi.{' '}
                  <Link
                    to={`/tekshirish?tur=video&yozish=1&bildirishnoma=${b.id}&kanal=${encodeURIComponent(b.kanal ?? "")}${
                      b.material.havola ? `&havola=${encodeURIComponent(b.material.havola)}` : ''
                    }`}
                    className="text-brand underline"
                  >
                    Ekrandan yozib tekshirish →
                  </Link>
                </span>
              )}
              {b.material.yuklash_xatosi && (
                <span className="text-amber-700" title={b.material.yuklash_xatosi}>
                  · Yuklash xatosi: {b.material.yuklash_xatosi}
                </span>
              )}
            </div>
            <div className="px-4 py-4">
              <TextSections
                report={h}
                selected={selected}
                select={select}
                evidence={b.tasnif?.dalil ?? []}
                seek={h.kirish_turi === 'video' && !sample ? seek : undefined}
              />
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
          <CreativeBadge k={h.kreativ} />
          {h.yashirin_reklama && (native || h.yashirin_reklama.xulosa) && <NativeSignals n={h.yashirin_reklama} />}
          <Card>
            <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
              <SectionTitle>
                {native ? 'Mahsulotga oid boshqa topilmalar' : 'Qonunning qaysi talablariga zid'} ({h.topilmalar.length})
              </SectionTitle>
              {h.sanksiya &&
                !native &&
                (b.holat === 'tasdiqlangan' ? (
                  <span className="text-base text-slate-700">
                    Jarima: <span className="text-lg font-bold text-slate-900">{fineSom(h.sanksiya)}</span> ({fineBhm(h.sanksiya)})
                  </span>
                ) : (
                  <span className="text-xs text-slate-400" title="Jarima inspektor qoidabuzarlikni tasdiqlagandan keyin hisoblanadi">
                    Tasdiqlansa: ~{fineSom(h.sanksiya)}
                  </span>
                ))}
            </div>
            <ul className="space-y-3">
              {rank(h).map((t) => (
                <Violation key={t.id} t={t} selected={selected === t.id} select={() => select(t.id)} />
              ))}
            </ul>
            <div className="mt-4">
              <UnverifiedGuesses guesses={h.taxminlar} />
            </div>
          </Card>

          <EvidenceCard b={b} />

          <div className="grid grid-cols-1 gap-5 sm:grid-cols-2">
            <Card>
              <SectionTitle className="mb-3">Manba</SectionTitle>
              <dl className="space-y-2 text-sm">
                <InfoRow k="Platforma">{PLATFORM[b.manba.platforma]}</InfoRow>
                <InfoRow k="Turi">{meta?.kanal_turlari[b.manba.tur] ?? b.manba.tur}</InfoRow>
                {b.manba.auditoriya !== null && <InfoRow k="Auditoriya">{shortNumber(b.manba.auditoriya)} obunachi</InfoRow>}
                <InfoRow k="Ishlar">
                  <SourceCases m={b.manba} />
                </InfoRow>
              </dl>
              {b.manba.havola && (
                <a href={b.manba.havola} target="_blank" rel="noreferrer noopener" className="mt-4 block text-sm font-medium text-brand hover:underline">
                  Manba sahifasini ochish ↗
                </a>
              )}
            </Card>

            <Card>
              <SectionTitle className="mb-3">Hujjatlar va dalil</SectionTitle>
              {b.asl_post?.holat === 'ochirilgan' && <DeletedBadge className="mb-3" />}
              <ul className="space-y-2 text-sm">
                <li>
                  <Link to={`/natija/${h.id}`} className="font-medium text-brand hover:underline">
                    To'liq tahlil hisoboti →
                  </Link>
                </li>
                {!sample && (
                  <li>
                    <a href={pdfUrl(h.id)} target="_blank" rel="noreferrer" className="font-medium text-brand hover:underline">
                      PDF hisobot ↗
                    </a>
                  </li>
                )}
                <li className="flex flex-wrap gap-x-3 gap-y-1">
                  <span className="text-slate-500">Qonun:</span>
                  {articles.map((m) => (
                    <Link key={m} to={`/qonun/${m}`} className="font-medium text-brand hover:underline">
                      {m}-modda
                    </Link>
                  ))}
                </li>
              </ul>
              <div className="mt-4 border-t border-slate-100 pt-3 text-xs text-slate-500">
                <div>Nusxa olingan: {time(h.dalil.olingan_vaqt)}</div>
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

function InfoRow({ k, children }: { k: string; children: ReactNode }) {
  return (
    <div className="flex justify-between gap-3">
      <dt className="text-slate-500">{k}</dt>
      <dd className="text-right font-medium text-slate-800">{children}</dd>
    </div>
  )
}

/** Bitta qoidabuzarlik: nima topildi, qonundagi so'zlar, qisqa tavsiya. */
function Violation({ t, selected, select }: { t: Finding; selected: boolean; select: () => void }) {
  const k = SEVERITY_CLASS[t.daraja]
  const [all, setAll] = useState(false)
  const quotes = all ? t.iqtiboslar : t.iqtiboslar.slice(0, 1)
  return (
    <li
      id={`buzilish-${t.id}`}
      onClick={select}
      className={`scroll-mt-24 rounded-xl border p-4 transition ${selected ? 'border-slate-900/50 ring-2 ring-slate-900/30' : 'border-slate-200'}`}
    >
      <div className="flex items-start gap-2.5">
        <SeverityIcon severity={t.daraja} className={`mt-0.5 size-5 shrink-0 ${k.text}`} />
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
          <div className={`rounded-lg px-3 py-2 text-sm ${k.bg}`}>
            <span className="font-semibold">Yetishmaydi:</span> {t.yetishmaydi.join(', ')}
          </div>
        )}
        {quotes.map((q, i) => (
          <QuoteBlock key={i} excerpt={q} />
        ))}
        {t.iqtiboslar.length > 1 && (
          <button
            type="button"
            onClick={(e) => (e.stopPropagation(), setAll(!all))}
            className="text-sm font-medium text-brand hover:underline"
          >
            {all ? 'Kamroq' : `Yana ${t.iqtiboslar.length - 1} ta iqtibos`}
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
function ClassificationBlock({ b, sample, setB }: { b: B; sample: boolean; setB: (b: B) => void }) {
  const t = b.tasnif!
  return (
    <div className="mt-4 space-y-2 rounded-xl border border-slate-200 bg-slate-50 px-4 py-3">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="text-xs font-semibold tracking-wide text-slate-500 uppercase">Post turi</span>
        <KindBadge classification={t} />
        <span className="text-xs text-slate-500">
          {t.manba === 'llm' ? 'LLM tasnifi' : 'qoidalar'} · ishonch {Math.round((t.ishonch ?? 0) * 100)}%
          {t.belgi_bor ? ' · reklama belgisi bor' : ' · reklama belgisi yo\'q'}
        </span>
      </div>
      <KindReason classification={t} className="text-sm!" />
      {!!t.dalil?.length && (
        <div className="flex flex-wrap gap-1.5">
          {(t.dalil ?? []).map((d) => (
            <mark key={d} className="rounded bg-sariq-mark px-1.5 py-0.5 text-xs text-slate-900">«{maskNumbers(d)}»</mark>
          ))}
        </div>
      )}
      {!!t.belgilar?.length && (
        <p className="text-xs text-slate-500">
          Belgilar: {t.belgilar.map((x) => `${x.belgi} «${maskNumbers(x.iqtibos)}»`).join(' · ')}
        </p>
      )}
      {b.kanal && b.post_id && (
        <KindButtons
          classification={t}
          post={{ platforma: b.manba.platforma, kanal: b.kanal, post_id: b.post_id }}
          sample={sample}
          onChanged={(kind) => setB({ ...b, tasnif: { ...t, inspektor_turi: kind } })}
        />
      )}
    </div>
  )
}

/** Yashirin reklama ehtimoli: to'lov (reklama shartnomasi) fakti. Tasdiqlandi -> 18-modda SARIQ; tasdiqlanmadi -> yopiladi. */
function PaymentPanel({ b, setB }: { b: B; setB: (b: B) => void }) {
  const [note, setNote] = useState('')
  const [sending, setSending] = useState<'ha' | "yo'q" | null>(null)
  const [error, setError] = useState<string | null>(null)
  async function send(confirmed: boolean) {
    setSending(confirmed ? 'ha' : "yo'q")
    setError(null)
    try {
      setB(await paymentDecision(b, confirmed, note.trim() || null))
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setSending(null)
    }
  }
  return (
    <div className="no-print mt-5 border-t border-slate-100 pt-4">
      <p className="mb-2 text-sm text-slate-600">
        To'lov fakti aniqlandimi? Tasdiqlansa — 18-modda bo'yicha SARIQ topilma (jarima bilan) qo'shiladi; tasdiqlanmasa — bildirishnoma yopiladi.
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <input
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder="Izoh: shartnoma, xat raqami (ixtiyoriy)"
          className={`${INPUT} min-w-48 grow basis-full sm:basis-0`}
        />
        <Button className="grow sm:grow-0" loading={sending === 'ha'} onClick={() => send(true)}>
          ✓ To'lov tasdiqlandi
        </Button>
        <Button variant="ikkinchi" className="grow sm:grow-0" loading={sending === "yo'q"} onClick={() => send(false)}>
          ✕ Tasdiqlanmadi
        </Button>
      </div>
      {error && <p className="mt-2 text-sm text-qizil">{error}</p>}
    </div>
  )
}

function DecisionPanel({ b, sample, setB }: { b: B; sample: boolean; setB: (b: B) => void }) {
  const [note, setNote] = useState(b.izoh ?? '')
  const [sending, setSending] = useState<AlertStatus | null>(null)
  const [error, setError] = useState<string | null>(null)
  const closed = b.holat === 'tasdiqlangan' || b.holat === 'rad_etilgan' || b.holat === 'bekor_qilindi'

  async function edit(status: AlertStatus) {
    setSending(status)
    setError(null)
    try {
      setB(await updateAlert(b, { holat: status, izoh: note.trim() || null }, sample))
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setSending(null)
    }
  }

  if (closed)
    return (
      <div className="no-print mt-5 flex flex-wrap items-center gap-3 border-t border-slate-100 pt-4 text-sm">
        <span className="text-slate-600">
          {b.holat === 'tasdiqlangan'
            ? 'Inspektor qoidabuzarlikni tasdiqlagan.'
            : b.holat === 'bekor_qilindi'
              ? (b.tizim_sababi ?? 'Tizim tomonidan bekor qilindi (qoida o\'zgardi).')
              : 'Inspektor asossiz deb topgan.'}
          {b.izoh && <span className="text-slate-500"> Izoh: {b.izoh}</span>}
        </span>
        <Button variant="oddiy" className="ml-auto" loading={sending === 'korilmoqda'} onClick={() => edit('korilmoqda')}>
          Qayta ochish
        </Button>
      </div>
    )

  return (
    <div className="no-print mt-5 border-t border-slate-100 pt-4">
      <div className="flex flex-wrap items-center gap-2">
        <input
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder="Izoh (ixtiyoriy)"
          className={`${INPUT} min-w-48 grow basis-full sm:basis-0`}
        />
        {b.holat === 'yangi' && (
          <Button variant="ikkinchi" className="grow sm:grow-0" loading={sending === 'korilmoqda'} onClick={() => edit('korilmoqda')}>
            Ko'rib chiqishga olish
          </Button>
        )}
        <Button className="grow sm:grow-0" loading={sending === 'tasdiqlangan'} onClick={() => edit('tasdiqlangan')}>
          ✓ Qoidabuzarlikni tasdiqlash
        </Button>
        <Button variant="ikkinchi" className="grow sm:grow-0" loading={sending === 'rad_etilgan'} onClick={() => edit('rad_etilgan')}>
          ✕ Asossiz
        </Button>
      </div>
      {error && <p className="mt-2 text-sm text-qizil">{error}</p>}
    </div>
  )
}
