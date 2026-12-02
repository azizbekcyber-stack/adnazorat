// Tekshirish formasi: matn, rasm, video yoki Telegram havola. Natija tayyor bo'lgach Natija ekrani ochiladi.
import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { Link, useNavigate } from 'react-router'
import { DarajaBelgi } from '../components/DarajaBelgi'
import { FaylTanlash } from '../components/FaylTanlash'
import { Card, INPUT, Maydon, SahifaSarlavha, Spinner, Tugma, XatoBlok } from '../components/ui'
import { metaOl, tahlilHavola, tahlilMatn, tahlilRasm, tahlilVideo, type Qoshimcha } from '../lib/api'
import { bayt, davomiylik, MANBA_TURI } from '../lib/format'
import { NAMUNA_PREFIX, NAMUNALAR, type NamunaKalit } from '../lib/mock'
import type { Hisobot } from '../lib/types'

type Yorliq = 'matn' | 'rasm' | 'video' | 'havola'

const MAX_MATN = 20_000
const MAX_RASM = 15 * 1024 * 1024
const MAX_VIDEO = 100 * 1024 * 1024
const MAX_VIDEO_S = 180
const RASM_TURLARI = ['image/jpeg', 'image/png', 'image/webp']
const VIDEO_TURLARI = ['video/mp4', 'video/quicktime', 'video/webm']
const TG_HAVOLA = /^(https?:\/\/)?(t\.me|telegram\.me)\/(s\/)?[A-Za-z0-9_]{4,}\/\d+\/?(\?.*)?$/

const YUKLANISH_MATNI: Record<Yorliq, string> = {
  matn: "Matn qoidalar bo'yicha tekshirilmoqda…",
  rasm: "Rasmdagi matn o'qilmoqda (OCR), keyin qoidalar tekshiriladi…",
  video: "Video tahlil qilinmoqda: kadrlar, nutq va reklama qismlari. Bu bir necha daqiqa cho'zilishi mumkin…",
  havola: 'Telegram post yuklanmoqda va tekshirilmoqda…',
}

export function Tekshirish() {
  const navigate = useNavigate()
  const [yorliq, setYorliq] = useState<Yorliq>('matn')
  const [matn, setMatn] = useState('')
  const [rasm, setRasm] = useState<File | null>(null)
  const [video, setVideo] = useState<File | null>(null)
  const [videoUzunlik, setVideoUzunlik] = useState<number | null>(null)
  const [izohMatn, setIzohMatn] = useState('')
  const [havola, setHavola] = useState('')
  const [q, setQ] = useState<Qoshimcha>({})
  const [yuklanmoqda, setYuklanmoqda] = useState(false)
  const [xato, setXato] = useState<string | null>(null)
  const [bosqich, setBosqich] = useState<string | null>(null)

  const tayyor =
    (yorliq === 'matn' && matn.trim().length > 0 && matn.length <= MAX_MATN) ||
    (yorliq === 'rasm' && rasm !== null) ||
    (yorliq === 'video' && video !== null) ||
    (yorliq === 'havola' && TG_HAVOLA.test(havola.trim()))

  async function yubor(e?: FormEvent) {
    e?.preventDefault()
    if (!tayyor || yuklanmoqda) return
    setYuklanmoqda(true)
    setXato(null)
    setBosqich(null)
    try {
      let h: Hisobot
      if (yorliq === 'matn') h = await tahlilMatn(matn, q)
      else if (yorliq === 'rasm') h = await tahlilRasm(rasm!, { ...q, izoh_matn: izohMatn || undefined })
      else if (yorliq === 'video') h = await tahlilVideo(video!, { ...q, izoh_matn: izohMatn || undefined }, setBosqich)
      else h = await tahlilHavola(havola.trim())
      navigate(`/natija/${h.id}`, { state: { hisobot: h } })
    } catch (err) {
      setXato(err instanceof Error ? err.message : String(err))
      setYuklanmoqda(false)
    }
  }

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <SahifaSarlavha
        title="Reklamani tekshirish"
        tavsif="«Reklama to'g'risida»gi qonun (O'RQ-776) bo'yicha: buzilgan modda, qonundan iqtibos va taxminiy jarima."
      />

      <Card className="relative p-0! sm:p-0!">
        <div role="tablist" className="grid grid-cols-4 border-b border-slate-200">
          {(
            [
              ['matn', 'Matn', IkonkaMatn],
              ['rasm', 'Rasm', IkonkaRasm],
              ['video', 'Video', IkonkaVideo],
              ['havola', 'Havola', IkonkaHavola],
            ] as const
          ).map(([k, nomi, Ik]) => (
            <button
              key={k}
              type="button"
              role="tab"
              aria-selected={yorliq === k}
              disabled={yuklanmoqda}
              onClick={() => (setYorliq(k), setXato(null))}
              className={`-mb-px flex flex-col items-center gap-1 border-b-2 px-2 py-3 text-sm font-medium transition sm:flex-row sm:justify-center sm:gap-2 ${
                yorliq === k ? 'border-brand text-brand' : 'border-transparent text-slate-500 hover:text-slate-800'
              }`}
            >
              <Ik />
              {nomi}
            </button>
          ))}
        </div>

        <form onSubmit={yubor} className="space-y-5 p-5 sm:p-6">
          {yorliq === 'matn' && (
            <div>
              <textarea
                value={matn}
                onChange={(e) => setMatn(e.target.value)}
                onKeyDown={(e) => (e.ctrlKey || e.metaKey) && e.key === 'Enter' && yubor()}
                rows={8}
                autoFocus
                placeholder="Reklama matnini shu yerga qo'ying. Masalan: iPhone 15 Pro atigi 899$! Faqat bugun -50%."
                className={`${INPUT} resize-y text-base leading-relaxed`}
              />
              <div className="mt-1 flex justify-between text-xs text-slate-500">
                <span>Ctrl + Enter: tekshirish</span>
                <span className={matn.length > MAX_MATN ? 'font-semibold text-qizil' : ''}>
                  {matn.length.toLocaleString('ru')} / {MAX_MATN.toLocaleString('ru')}
                </span>
              </div>
            </div>
          )}

          {yorliq === 'rasm' && (
            <>
              <FaylTanlash
                accept={RASM_TURLARI.join(',')}
                fayl={rasm}
                setFayl={setRasm}
                joylashtirish
                tekshir={(f) =>
                  !RASM_TURLARI.includes(f.type)
                    ? 'Faqat JPG, PNG yoki WEBP rasm.'
                    : f.size > MAX_RASM
                      ? `Rasm 15 MB dan katta (${bayt(f.size)}).`
                      : null
                }
                ikonka={<IkonkaRasm className="size-10" />}
                matn="Rasmni shu yerga tashlang yoki tanlang"
                izoh="Banner, skrinshot yoki foto · JPG, PNG, WEBP · 15 MB gacha · Ctrl+V ham ishlaydi"
                korinish={(url) => <img src={url} alt="Tanlangan rasm" className="mx-auto max-h-96 object-contain" />}
              />
              <Maydon label="Post matni" ixtiyoriy yordam="Rasm ostidagi yozuv bo'lsa, u ham tekshiriladi.">
                <textarea value={izohMatn} onChange={(e) => setIzohMatn(e.target.value)} rows={2} className={INPUT} />
              </Maydon>
            </>
          )}

          {yorliq === 'video' && (
            <>
              <FaylTanlash
                accept={VIDEO_TURLARI.join(',')}
                fayl={video}
                setFayl={(f) => (setVideo(f), setVideoUzunlik(null))}
                tekshir={(f) =>
                  !VIDEO_TURLARI.includes(f.type)
                    ? 'Faqat MP4, MOV yoki WEBM video.'
                    : f.size > MAX_VIDEO
                      ? `Video 100 MB dan katta (${bayt(f.size)}).`
                      : null
                }
                ikonka={<IkonkaVideo className="size-10" />}
                matn="Videoni shu yerga tashlang yoki tanlang"
                izoh="MP4, MOV, WEBM · 3 daqiqagacha · 100 MB gacha"
                korinish={(url) => (
                  <video
                    src={url}
                    controls
                    className="mx-auto max-h-96"
                    onLoadedMetadata={(e) => setVideoUzunlik(e.currentTarget.duration)}
                  />
                )}
              />
              {videoUzunlik !== null && videoUzunlik > MAX_VIDEO_S && (
                <XatoBlok sarlavha="Video uzun">
                  {davomiylik(videoUzunlik)}. Server 3 daqiqagacha videoni qabul qiladi, kerakli qismini qirqib yuboring.
                </XatoBlok>
              )}
              <Maydon label="Post matni" ixtiyoriy>
                <textarea value={izohMatn} onChange={(e) => setIzohMatn(e.target.value)} rows={2} className={INPUT} />
              </Maydon>
            </>
          )}

          {yorliq === 'havola' && (
            <Maydon label="Telegram post havolasi" yordam="Ochiq kanaldagi post: https://t.me/kanal_nomi/12345">
              <input
                value={havola}
                onChange={(e) => setHavola(e.target.value)}
                autoFocus
                inputMode="url"
                placeholder="https://t.me/kanal_nomi/12345"
                className={`${INPUT} text-base`}
              />
              {havola.trim() !== '' && !TG_HAVOLA.test(havola.trim()) && (
                <span className="mt-1 block text-xs text-qizil">Havola https://t.me/kanal/12345 ko'rinishida bo'lsin.</span>
              )}
            </Maydon>
          )}

          {yorliq !== 'havola' && <QoshimchaMaydonlar q={q} setQ={setQ} />}

          {xato && <XatoBlok sarlavha="Tekshirib bo'lmadi">{xato}</XatoBlok>}

          <Tugma type="submit" disabled={!tayyor} yuklanmoqda={yuklanmoqda} className="w-full py-3 text-base">
            {yuklanmoqda ? 'Tekshirilmoqda…' : 'Tekshirish'}
          </Tugma>
        </form>

        {yuklanmoqda && (
          <div className="absolute inset-0 flex flex-col items-center justify-center gap-3 rounded-2xl bg-white/85 px-6 text-center backdrop-blur-[1px]">
            <Spinner className="size-8 text-brand" />
            <p className="font-medium text-slate-700">{YUKLANISH_MATNI[yorliq]}</p>
            {yorliq === 'video' && bosqich && (
              <p className="text-sm text-slate-500">
                Bosqich: <span className="font-semibold text-slate-700">{bosqich}</span>
              </p>
            )}
          </div>
        )}
      </Card>

      <Namunalar />
    </div>
  )
}

function QoshimchaMaydonlar({ q, setQ }: { q: Qoshimcha; setQ: (q: Qoshimcha) => void }) {
  const [manbaTurlari, setManbaTurlari] = useState<string[]>(Object.keys(MANBA_TURI))
  useEffect(() => {
    metaOl().then((m) => m.manba_turlari?.length && setManbaTurlari(m.manba_turlari))
  }, [])
  const toldirilgan = Object.values(q).filter(Boolean).length

  return (
    <details className="group rounded-xl border border-slate-200">
      <summary className="flex cursor-pointer list-none items-center justify-between px-4 py-3 text-sm font-medium text-slate-700">
        <span>
          Qo'shimcha ma'lumot
          <span className="font-normal text-slate-500">
            {toldirilgan ? ` · ${toldirilgan} ta to'ldirilgan` : ' · aniqroq natija uchun'}
          </span>
        </span>
        <span className="text-slate-400 transition group-open:rotate-180">▾</span>
      </summary>
      <div className="grid grid-cols-1 gap-4 border-t border-slate-200 p-4 sm:grid-cols-2">
        <Maydon label="Manba turi" ixtiyoriy>
          <select
            value={q.manba_turi ?? ''}
            onChange={(e) => setQ({ ...q, manba_turi: e.target.value || undefined })}
            className={INPUT}
          >
            <option value="">Tanlanmagan</option>
            {manbaTurlari.map((m) => (
              <option key={m} value={m}>
                {MANBA_TURI[m] ?? m}
              </option>
            ))}
          </select>
        </Maydon>
        <Maydon label="Sana" ixtiyoriy yordam="Post yoki rasm sanasi. Bo'lmasa bugungi sana olinadi.">
          <input
            type="date"
            value={q.sana ?? ''}
            onChange={(e) => setQ({ ...q, sana: e.target.value || undefined })}
            className={INPUT}
          />
        </Maydon>
        <div className="sm:col-span-2">
          <Maydon label="Kanal yoki manba havolasi" ixtiyoriy yordam="Masalan @kanal_nomi. Kanal turi qoidalarga ta'sir qiladi.">
            <input
              value={q.kanal ?? ''}
              onChange={(e) => setQ({ ...q, kanal: e.target.value || undefined })}
              placeholder="@kanal_nomi yoki https://…"
              className={INPUT}
            />
          </Maydon>
        </div>
      </div>
    </details>
  )
}

function Namunalar() {
  const kalitlar = Object.keys(NAMUNALAR) as NamunaKalit[]
  return (
    <div>
      <h2 className="mb-3 text-sm font-semibold text-slate-600">Namuna natijalar</h2>
      <ul className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        {kalitlar.map((k) => {
          const n = NAMUNALAR[k]
          return (
            <li key={k}>
              <Link
                to={`/natija/${NAMUNA_PREFIX}${k}`}
                className="flex h-full items-center gap-3 rounded-xl border border-slate-200 bg-white px-4 py-3 text-sm transition hover:border-slate-300 hover:shadow-sm"
              >
                <span className="min-w-0 flex-1">
                  <span className="block font-medium text-slate-800">{n.nomi}</span>
                  <span className="block truncate text-slate-500">{n.hisobot.matn}</span>
                </span>
                <DarajaBelgi daraja={n.hisobot.daraja} />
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

const IkonkaMatn = ({ className }: { className?: string }) => (
  <Svg className={className}>
    <path d="M4 6h16M4 12h16M4 18h10" />
  </Svg>
)
const IkonkaRasm = ({ className }: { className?: string }) => (
  <Svg className={className}>
    <rect x="3" y="4" width="18" height="16" rx="2" />
    <circle cx="9" cy="10" r="2" />
    <path d="M21 16l-5-5-9 9" />
  </Svg>
)
const IkonkaVideo = ({ className }: { className?: string }) => (
  <Svg className={className}>
    <rect x="3" y="5" width="13" height="14" rx="2" />
    <path d="M16 10l5-3v10l-5-3z" />
  </Svg>
)
const IkonkaHavola = ({ className }: { className?: string }) => (
  <Svg className={className}>
    <path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1" />
    <path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1" />
  </Svg>
)
