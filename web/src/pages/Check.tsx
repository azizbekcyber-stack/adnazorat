// Tekshirish formasi: matn, rasm, video yoki havola (Telegram/Instagram post, kanal yoki akkaunt: oxirgi N post).
// Bitta post -> Natija ekrani; kanal yoki akkaunt -> Tekshiruv ekrani (/tekshiruv/:id, jarayon jonli).
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { SeverityBadge } from '../components/SeverityBadge'
import { FilePicker } from '../components/FilePicker'
import { ScreenRecorder } from '../components/ScreenRecorder'
import { attachVideo } from '../lib/monitoring'
import { Card, INPUT, Field, PageHeader, Spinner, Chevron, Button, ErrorBlock } from '../components/ui'
import { getMeta, analyzeUrl, analyzeText, analyzeImage, analyzeVideo, type Extra } from '../lib/api'
import { bytes, duration, SOURCE_KIND } from '../lib/format'
import { MOCK } from '../lib/connection'
import { SAMPLE_PREFIX } from '../lib/sampleId'
import type { SampleKey, SAMPLES as SamplesT } from '../lib/mock'
import type { Report } from '../lib/types'
import {
  detectLink,
  detectOnServer,
  estimateLinkCheck,
  LINK_KIND,
  listLinkChecks,
  N_CHOICES,
  N_DEFAULT,
  startLinkCheck,
  type AccountKind,
  type LinkEstimate,
  type LinkCheckSummary,
} from '../lib/linkCheck'

type Tag = 'matn' | 'rasm' | 'video' | 'havola'

const MAX_TEXT = 20_000
const MAX_IMAGE = 15 * 1024 * 1024
const MAX_VIDEO = 100 * 1024 * 1024
const MAX_VIDEO_S = 180
const IMAGE_TYPES = ['image/jpeg', 'image/png', 'image/webp']
const VIDEO_TYPES = ['video/mp4', 'video/quicktime', 'video/webm']
const ACCOUNT_NAME = /^@?[A-Za-z0-9._]{1,30}$/

const LOADING_TEXT: Record<Tag, string> = {
  matn: "Matn qoidalar bo'yicha tekshirilmoqda…",
  rasm: "Rasmdagi matn o'qilmoqda (OCR), keyin qoidalar tekshiriladi…",
  video: "Video tahlil qilinmoqda: kadrlar, nutq va reklama qismlari. Bu bir necha daqiqa cho'zilishi mumkin…",
  havola: 'Post yuklanmoqda va tekshirilmoqda…',
}

export function CheckPage() {
  const navigate = useNavigate()
  // ?tur=video&yozish=1&bildirishnoma=<id>&havola=<asl post>&kanal=<akkaunt>: "Video qo'lda yuklansin" kartasidan
  const [sp] = useSearchParams()
  const forAlert = /^[0-9a-f]{12}$/.test(sp.get('bildirishnoma') ?? '') ? sp.get('bildirishnoma') : null
  const [tag, setTag] = useState<Tag>(sp.get('tur') === 'video' ? 'video' : 'havola')
  const [text, setText] = useState('')
  const [image, setImage] = useState<File | null>(null)
  const [video, setVideo] = useState<File | null>(null)
  const [videoLength, setVideoLength] = useState<number | null>(null)
  const [noteText, setNoteText] = useState('')
  const [link, setLink] = useState('')
  const [account, setAccount] = useState('')
  const [n, setN] = useState<number>(N_DEFAULT)
  const [estimate, setEstimate] = useState<LinkEstimate | null>(null)
  const [accountKind, setAccountKind] = useState<AccountKind>('bloger')
  const [kindFromRegistry, setKindFromRegistry] = useState(false)
  const detected = detectLink(link)
  const many = detected?.kind === 'tg_kanal' || detected?.kind === 'ig_akkaunt'
  const needsAccount = detected?.kind === 'ig_post' && !detected.name
  const recorded = useRef<File | null>(null)

  /** The video's length for the 3-minute check. A recording: the recorder's clock (already set). A file without
   *  duration metadata (Infinity / NaN): seek far ahead so the browser computes it; still unknown -> no client
   *  check, the server measures it after rewrapping. */
  function readLength(el: HTMLVideoElement) {
    if (video && video === recorded.current) return
    if (Number.isFinite(el.duration) && el.duration > 0) {
      setVideoLength(el.duration)
      return
    }
    setVideoLength(null)
    const done = () => {
      el.removeEventListener('durationchange', done)
      if (Number.isFinite(el.duration) && el.duration > 0) setVideoLength(el.duration)
      el.currentTime = 0
    }
    el.addEventListener('durationchange', done)
    el.currentTime = 1e101
  }

  const [q, setQ] = useState<Extra>(() => ({
    havola: sp.get('havola') || undefined,
    kanal: sp.get('kanal') || undefined,
  }))
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [stage, setStage] = useState<string | null>(null)

  const ready =
    (tag === 'matn' && text.trim().length > 0 && text.length <= MAX_TEXT) ||
    (tag === 'rasm' && image !== null) ||
    (tag === 'video' && video !== null) ||
    (tag === 'havola' && detected !== null && (!needsAccount || !account.trim() || ACCOUNT_NAME.test(account.trim())))

  useEffect(() => {
    if (tag !== 'havola' || !many || !detected) return
    let cancelled = false
    estimateLinkCheck(detected.platform, n)
      .then((e) => !cancelled && setEstimate(e))
      .catch(() => !cancelled && setEstimate(null))
    return () => {
      cancelled = true
    }
  }, [tag, many, detected?.platform, n]) // eslint-disable-line react-hooks/exhaustive-deps

  // Akkaunt turi: manba kuzatuv registrida bo'lsa, o'shandan (inspektor o'zgartira oladi)
  const linkKey = detected ? `${detected.platform}/${detected.name ?? ''}` : ''
  useEffect(() => {
    if (tag !== 'havola' || !linkKey) return
    let cancelled = false
    const t = setTimeout(() => {
      detectOnServer(link.trim())
        .then((d) => {
          if (cancelled) return
          const known = d.registr_turi === 'brend' || d.registr_turi === 'bloger'
          setKindFromRegistry(known)
          if (known) setAccountKind(d.registr_turi as AccountKind)
        })
        .catch(() => {})
    }, 300)
    return () => {
      cancelled = true
      clearTimeout(t)
    }
  }, [tag, linkKey]) // eslint-disable-line react-hooks/exhaustive-deps

  async function send(e?: FormEvent) {
    e?.preventDefault()
    if (!ready || loading) return
    setLoading(true)
    setError(null)
    setStage(null)
    try {
      let h: Report
      if (tag === 'matn') h = await analyzeText(text, q)
      else if (tag === 'rasm') h = await analyzeImage(image!, { ...q, izoh_matn: noteText || undefined })
      else if (tag === 'video') {
        h = await analyzeVideo(video!, { ...q, izoh_matn: noteText || undefined }, setStage)
        if (forAlert) {
          // the alert's next report version; its evidence package is built from this video (with the link)
          setStage('bildirishnomaga biriktirilmoqda…')
          await attachVideo(forAlert, h.id)
          navigate(`/kuzatuv/${forAlert}`)
          return
        }
      }
      else if (detected?.kind === 'tg_post') h = await analyzeUrl(link.trim())
      else {
        // kanal, akkaunt yoki Instagram post: fon vazifasi, jarayon Tekshiruv ekranida
        const job = await startLinkCheck(link.trim(), many ? n : 1, needsAccount ? account.trim() || undefined : undefined, accountKind)
        navigate(`/tekshiruv/${job.id}`)
        return
      }
      navigate(`/natija/${h.id}`, { state: { report: h } })
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
      setLoading(false)
    }
  }

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <PageHeader
        title="Reklamani tekshirish"
        description="«Reklama to'g'risida»gi qonun (O'RQ-776) bo'yicha: buzilgan modda, qonundan iqtibos va taxminiy jarima."
      />

      <Card className="relative p-0! sm:p-0!">
        <div role="tablist" className="grid grid-cols-4 border-b border-slate-200">
          {(
            [
              ['havola', 'Havola', LinkIcon],
              ['video', 'Video', VideoIcon],
              ['rasm', 'Rasm', ImageIcon],
              ['matn', 'Matn', TextIcon],
            ] as const
          ).map(([k, name, TabIcon]) => (
            <button
              key={k}
              type="button"
              role="tab"
              aria-selected={tag === k}
              disabled={loading}
              onClick={() => (setTag(k), setError(null))}
              className={`-mb-px flex flex-col items-center gap-1 border-b-2 px-2 py-3 text-sm font-medium transition sm:flex-row sm:justify-center sm:gap-2 ${
                tag === k ? 'border-brand text-brand' : 'border-transparent text-slate-500 hover:text-slate-800'
              }`}
            >
              <TabIcon />
              {name}
            </button>
          ))}
        </div>

        <form onSubmit={send} className="space-y-5 p-5 sm:p-6">
          {tag === 'matn' && (
            <div>
              <textarea
                value={text}
                onChange={(e) => setText(e.target.value)}
                onKeyDown={(e) => (e.ctrlKey || e.metaKey) && e.key === 'Enter' && send()}
                rows={8}
                autoFocus
                placeholder="Reklama matnini shu yerga qo'ying. Masalan: iPhone 15 Pro atigi 899$! Faqat bugun -50%."
                className={`${INPUT} resize-y text-base leading-relaxed`}
              />
              <div className="mt-1 flex justify-between text-xs text-slate-500">
                <span>Ctrl + Enter: tekshirish</span>
                <span className={text.length > MAX_TEXT ? 'font-semibold text-qizil' : ''}>
                  {text.length.toLocaleString('ru')} / {MAX_TEXT.toLocaleString('ru')}
                </span>
              </div>
            </div>
          )}

          {tag === 'rasm' && (
            <>
              <FilePicker
                accept={IMAGE_TYPES.join(',')}
                file={image}
                setFile={setImage}
                pasteHint
                check={(f) =>
                  !IMAGE_TYPES.includes(f.type)
                    ? 'Faqat JPG, PNG yoki WEBP rasm.'
                    : f.size > MAX_IMAGE
                      ? `Rasm 15 MB dan katta (${bytes(f.size)}).`
                      : null
                }
                icon={<ImageIcon className="size-10" />}
                text="Rasmni shu yerga tashlang yoki tanlang"
                note="Banner, skrinshot yoki foto · JPG, PNG, WEBP · 15 MB gacha · Ctrl+V ham ishlaydi"
                view={(url) => <img src={url} alt="Tanlangan rasm" className="mx-auto max-h-96 object-contain" />}
              />
              <Field label="Post matni" optional help="Rasm ostidagi yozuv bo'lsa, u ham tekshiriladi.">
                <textarea value={noteText} onChange={(e) => setNoteText(e.target.value)} rows={2} className={INPUT} />
              </Field>
            </>
          )}

          {tag === 'video' && (
            <>
              {forAlert && (
                <p className="rounded-lg bg-brand-bg px-3 py-2 text-sm text-slate-700">
                  Bildirishnoma #{forAlert}: Instagram API videoni bermadi. Postni oching, ekrandan yozib oling — tahlildan keyin
                  bildirishnomaga biriktiriladi va dalil paketi shu yozuvdan yaratiladi.
                </p>
              )}
              <ScreenRecorder
                highlight={sp.get('yozish') === '1'}
                onDone={(f, secs) => {
                  recorded.current = f
                  setVideo(f)
                  setVideoLength(secs) // the recorder's clock: the file itself has no duration
                }}
              />
              <FilePicker
                accept={VIDEO_TYPES.join(',')}
                file={video}
                setFile={(f) => (setVideo(f), setVideoLength(null))}
                check={(f) =>
                  !VIDEO_TYPES.includes(f.type)
                    ? 'Faqat MP4, MOV yoki WEBM video.'
                    : f.size > MAX_VIDEO
                      ? `Video 100 MB dan katta (${bytes(f.size)}).`
                      : null
                }
                icon={<VideoIcon className="size-10" />}
                text="Videoni shu yerga tashlang yoki tanlang"
                note="MP4, MOV, WEBM · 3 daqiqagacha · 100 MB gacha"
                view={(url) => (
                  <video
                    src={url}
                    controls
                    className="mx-auto max-h-96"
                    onLoadedMetadata={(e) => readLength(e.currentTarget)}
                  />
                )}
              />
              {videoLength !== null && videoLength > MAX_VIDEO_S && (
                <ErrorBlock title="Video uzun">
                  {duration(videoLength)}. Server 3 daqiqagacha videoni qabul qiladi, kerakli qismini qirqib yuboring.
                </ErrorBlock>
              )}
              <Field label="Post matni" optional>
                <textarea value={noteText} onChange={(e) => setNoteText(e.target.value)} rows={2} className={INPUT} />
              </Field>
              <Field label="Asl havola" optional help="Yozib olingan postning havolasi: dalil paketiga yoziladi.">
                <input
                  value={q.havola ?? ''}
                  onChange={(e) => setQ({ ...q, havola: e.target.value || undefined })}
                  inputMode="url"
                  placeholder="https://www.instagram.com/reel/KOD/"
                  className={INPUT}
                />
              </Field>
            </>
          )}

          {tag === 'havola' && (
            <div className="space-y-4">
              <Field
                label="Havola"
                help="Misollar: https://t.me/kanal/12345 (bitta post) · https://t.me/kanal yoki @kanal (kanal) · https://www.instagram.com/akkaunt/ (akkaunt) · https://www.instagram.com/reel/KOD/ (Instagram post)"
              >
                <input
                  value={link}
                  onChange={(e) => setLink(e.target.value)}
                  autoFocus
                  inputMode="url"
                  placeholder="t.me/kanal/123, @kanal, instagram.com/akkaunt yoki instagram.com/reel/KOD"
                  className={`${INPUT} text-base`}
                />
                {link.trim() !== '' &&
                  (detected ? (
                    <span className="mt-1 block text-xs text-slate-600">
                      Aniqlandi: <span className="font-semibold">{LINK_KIND[detected.kind]}</span>
                      {detected.name && ` · ${detected.name}`}
                      {many && ' · oxirgi postlar tekshiriladi'}
                    </span>
                  ) : (
                    <span className="mt-1 block text-xs text-qizil">
                      Havola tanilmadi: Telegram post yoki kanal, Instagram akkaunt yoki post havolasini kiriting.
                    </span>
                  ))}
              </Field>

              {needsAccount && (
                <Field
                  label="Akkaunt nomi"
                  optional
                  help="Bo'sh qolsa, post kuzatuvdagi Instagram akkauntlari ichidan qidiriladi. Boshqa akkauntniki bo'lsa, nomini yozing."
                >
                  <input value={account} onChange={(e) => setAccount(e.target.value)} placeholder="@akkaunt" className={INPUT} />
                </Field>
              )}

              {detected && detected.kind !== 'tg_post' && (
                <div className="space-y-2">
                  <span className="block text-sm font-medium text-slate-700">Akkaunt turi</span>
                  <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Akkaunt turi">
                    {(
                      [
                        ['bloger', 'Bloger', "boshqa brendlar reklamasi: yashirin reklama tekshiriladi"],
                        ['brend', 'Brend', "o'z mahsuloti reklamasi: yashirin reklama qo'llanmaydi"],
                      ] as const
                    ).map(([k, label, hint]) => (
                      <button
                        key={k}
                        type="button"
                        title={hint}
                        onClick={() => {
                          setAccountKind(k)
                          setKindFromRegistry(false)
                        }}
                        aria-pressed={accountKind === k}
                        className={`rounded-lg border px-4 py-2 text-sm font-semibold transition ${
                          accountKind === k ? 'border-brand bg-brand-bg text-brand' : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'
                        }`}
                      >
                        {label}
                      </button>
                    ))}
                    {kindFromRegistry && <span className="text-xs text-slate-500">kuzatuv registridan</span>}
                  </div>
                </div>
              )}

              {many && (
                <div className="space-y-2">
                  <span className="block text-sm font-medium text-slate-700">Nechta oxirgi post</span>
                  <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Postlar soni">
                    {N_CHOICES.map((k) => (
                      <button
                        key={k}
                        type="button"
                        onClick={() => setN(k)}
                        aria-pressed={n === k}
                        className={`rounded-lg border px-4 py-2 text-sm font-semibold transition ${
                          n === k ? 'border-brand bg-brand-bg text-brand' : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'
                        }`}
                      >
                        {k}
                      </button>
                    ))}
                  </div>
                  {estimate && (
                    <p className="text-xs text-slate-500">
                      Taxminan {Math.max(1, Math.round(estimate.vaqt_s / 60))} daqiqa va ~${estimate.narx_usd.toFixed(3)} ({estimate.asos}).
                      Manba kuzatuvga qo'shilmaydi, natija Tarix'da saqlanadi.
                    </p>
                  )}
                </div>
              )}
            </div>
          )}

          {tag !== 'havola' && <ExtraFields q={q} setQ={setQ} />}

          {error && (
            <ErrorBlock title="Tekshirib bo'lmadi">
              {error}
              {tag === 'havola' && /Video/.test(error) && (
                <button type="button" onClick={() => setTag('video')} className="ml-2 font-semibold underline">
                  Video bo'limiga o'tish
                </button>
              )}
            </ErrorBlock>
          )}

          <Button type="submit" disabled={!ready} loading={loading} className="w-full py-3 text-base">
            {loading ? 'Tekshirilmoqda…' : 'Tekshirish'}
          </Button>
        </form>

        {loading && (
          <div className="absolute inset-0 flex flex-col items-center justify-center gap-3 rounded-2xl bg-white/85 px-6 text-center backdrop-blur-[1px]">
            <Spinner className="size-8 text-brand" />
            <p className="font-medium text-slate-700">{LOADING_TEXT[tag]}</p>
            {tag === 'video' && stage && (
              <p className="text-sm text-slate-500">
                Bosqich: <span className="font-semibold text-slate-700">{stage}</span>
              </p>
            )}
          </div>
        )}
      </Card>

      <Samples />
    </div>
  )
}

function ExtraFields({ q, setQ }: { q: Extra; setQ: (q: Extra) => void }) {
  const [sourceKinds, setSourceKinds] = useState<string[]>(Object.keys(SOURCE_KIND))
  useEffect(() => {
    getMeta().then((m) => m.manba_turlari?.length && setSourceKinds(m.manba_turlari))
  }, [])
  const filled = Object.values(q).filter(Boolean).length

  return (
    <details className="group rounded-xl border border-slate-200">
      <summary className="flex cursor-pointer list-none items-center justify-between px-4 py-3 text-sm font-medium text-slate-700">
        <span>
          Qo'shimcha ma'lumot
          <span className="font-normal text-slate-500">
            {filled ? ` · ${filled} ta to'ldirilgan` : ' · aniqroq natija uchun'}
          </span>
        </span>
        <Chevron className="size-4 group-open:rotate-180" />
      </summary>
      <div className="grid grid-cols-1 gap-4 border-t border-slate-200 p-4 sm:grid-cols-2">
        <Field label="Manba turi" optional>
          <select
            value={q.manba_turi ?? ''}
            onChange={(e) => setQ({ ...q, manba_turi: e.target.value || undefined })}
            className={INPUT}
          >
            <option value="">Tanlanmagan</option>
            {sourceKinds.map((m) => (
              <option key={m} value={m}>
                {SOURCE_KIND[m] ?? m}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Sana" optional help="Post yoki rasm sanasi. Bo'lmasa bugungi sana olinadi.">
          <input
            type="date"
            value={q.sana ?? ''}
            onChange={(e) => setQ({ ...q, sana: e.target.value || undefined })}
            className={INPUT}
          />
        </Field>
        <div className="sm:col-span-2">
          <Field label="Kanal yoki manba havolasi" optional help="Masalan @kanal_nomi. Kanal turi qoidalarga ta'sir qiladi.">
            <input
              value={q.kanal ?? ''}
              onChange={(e) => setQ({ ...q, kanal: e.target.value || undefined })}
              placeholder="@kanal_nomi yoki https://…"
              className={INPUT}
            />
          </Field>
        </div>
      </div>
    </details>
  )
}

// Tablar tartibida: havola, video, rasm, matn.
const SAMPLE_ORDER: SampleKey[] = ['video_tahlili', 'rasm_tahlili', 'matn_tahlili', 'kanal_bilan', 'aksiya_muddati']

function Samples() {
  // Havola misollari: serverdagi haqiqiy havola tekshiruvlari (server yo'q bo'lsa bo'lim ko'rinmaydi)
  const [links, setLinks] = useState<LinkCheckSummary[]>([])
  useEffect(() => {
    listLinkChecks().then((r) => setLinks(r.filter((x) => x.tur === 'tekshiruv' && x.sanoqlar).slice(0, 4)))
  }, [])
  // namuna natijalar (soxta emas, lekin server ma'lumoti ham emas): faqat VITE_MOCK=1 da
  const [SAMPLES, setSamples] = useState<typeof SamplesT | null>(null)
  useEffect(() => {
    if (MOCK) void (import.meta.env.VITE_MOCK === '1' ? import('../lib/mock') : Promise.reject(new Error('namuna faqat VITE_MOCK=1 da'))).then((m) => setSamples(m.SAMPLES))
  }, [])
  const keys = SAMPLES ? SAMPLE_ORDER.filter((k) => k in SAMPLES) : []
  return (
    <div>
      <h2 className="mb-3 text-sm font-semibold text-slate-600">Namuna natijalar</h2>
      <ul className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        {links.map((c) => {
          const s = c.sanoqlar!
          return (
            <li key={c.id}>
              <Link
                to={`/tekshiruv/${c.id}`}
                className="flex h-full items-center gap-3 rounded-xl border border-slate-200 bg-white px-4 py-3 text-sm transition hover:border-slate-300 hover:shadow-sm"
              >
                <span className="min-w-0 flex-1">
                  <span className="block font-medium text-slate-800">
                    Havola: {c.manba} · {c.havola_turi ? LINK_KIND[c.havola_turi] : ''}
                  </span>
                  <span className="block truncate text-slate-500">
                    {s.tekshirildi} post · reklama {s.reklama} · noaniq {s.noaniq} · oddiy {s.oddiy}
                  </span>
                </span>
                {s.QIZIL > 0 ? <SeverityBadge severity="QIZIL" /> : s.SARIQ > 0 ? <SeverityBadge severity="SARIQ" /> : <SeverityBadge severity="YASHIL" />}
              </Link>
            </li>
          )
        })}
        {keys.map((k) => {
          const n = SAMPLES![k]
          return (
            <li key={k}>
              <Link
                to={`/natija/${SAMPLE_PREFIX}${k}`}
                className="flex h-full items-center gap-3 rounded-xl border border-slate-200 bg-white px-4 py-3 text-sm transition hover:border-slate-300 hover:shadow-sm"
              >
                <span className="min-w-0 flex-1">
                  <span className="block font-medium text-slate-800">{n.label}</span>
                  <span className="block truncate text-slate-500">{n.report.matn}</span>
                </span>
                <SeverityBadge severity={n.report.daraja} />
              </Link>
            </li>
          )
        })}
      </ul>
    </div>
  )
}

// ------------------------------------------------------------------ ikonkalar

function Svg({ className = 'size-5', children }: { className?: string; children: ReactNode }) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      {children}
    </svg>
  )
}

const TextIcon = ({ className }: { className?: string }) => (
  <Svg className={className}>
    <path d="M4 6h16M4 12h16M4 18h10" />
  </Svg>
)
const ImageIcon = ({ className }: { className?: string }) => (
  <Svg className={className}>
    <rect x="3" y="4" width="18" height="16" rx="2" />
    <circle cx="9" cy="10" r="2" />
    <path d="M21 16l-5-5-9 9" />
  </Svg>
)
const VideoIcon = ({ className }: { className?: string }) => (
  <Svg className={className}>
    <rect x="3" y="5" width="13" height="14" rx="2" />
    <path d="M16 10l5-3v10l-5-3z" />
  </Svg>
)
const LinkIcon = ({ className }: { className?: string }) => (
  <Svg className={className}>
    <path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1" />
    <path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1" />
  </Svg>
)
