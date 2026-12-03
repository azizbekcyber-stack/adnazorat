// "Ekrandan yozib olish": inspektor tanlagan brauzer tabi (yoki oyna) ovozi bilan yoziladi (getDisplayMedia +
// MediaRecorder), 3 daqiqagacha; tayyor fayl odatiy video tahliliga beriladi. API media_url bermagan postlar uchun.
import { useEffect, useRef, useState } from 'react'
import { duration } from '../lib/format'
import { Button } from './ui'

export const MAX_RECORD_S = 180

const MIMES = ['video/webm;codecs=vp9,opus', 'video/webm;codecs=vp8,opus', 'video/webm', 'video/mp4']

/** onDone(file, seconds): the length from the recorder's own clock (a MediaRecorder WebM has no duration in it). */
export function ScreenRecorder({
  onDone,
  highlight = false,
}: {
  onDone: (f: File, seconds: number) => void
  highlight?: boolean
}) {
  const [state, setState] = useState<'idle' | 'recording'>('idle')
  const [seconds, setSeconds] = useState(0)
  const [note, setNote] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const rec = useRef<MediaRecorder | null>(null)
  const timer = useRef<ReturnType<typeof setInterval> | null>(null)
  const supported = typeof navigator !== 'undefined' && !!navigator.mediaDevices?.getDisplayMedia && typeof MediaRecorder !== 'undefined'

  useEffect(
    () => () => {
      if (timer.current) clearInterval(timer.current)
      if (rec.current?.state === 'recording') rec.current.stop()
    },
    [],
  )

  async function start() {
    setError(null)
    setNote(null)
    let stream: MediaStream
    try {
      stream = await navigator.mediaDevices.getDisplayMedia({
        video: { frameRate: 30 },
        audio: true, // Chrome: "Tab ovozini ham ulashish" belgisi
        preferCurrentTab: false,
        selfBrowserSurface: 'exclude',
        systemAudio: 'include',
      } as DisplayMediaStreamOptions)
    } catch (e) {
      setError(e instanceof Error && e.name === 'NotAllowedError' ? 'Ekran ulashish bekor qilindi.' : `Ekran yozib bo'lmadi: ${String(e)}`)
      return
    }
    if (stream.getAudioTracks().length === 0)
      setNote("Ovoz yozilmayapti: tabni tanlashda «Tab ovozini ham ulashish» belgisini qo'ying (nutq tahlili uchun kerak).")
    const mime = MIMES.find((m) => MediaRecorder.isTypeSupported(m)) ?? ''
    const r = new MediaRecorder(stream, mime ? { mimeType: mime, videoBitsPerSecond: 2_500_000 } : undefined)
    const chunks: Blob[] = []
    let started = Date.now()
    r.ondataavailable = (e) => e.data.size && chunks.push(e.data)
    r.onstop = () => {
      stream.getTracks().forEach((t) => t.stop())
      if (timer.current) clearInterval(timer.current)
      setState('idle')
      const type = (r.mimeType || mime || 'video/webm').split(';')[0]
      const ext = type === 'video/mp4' ? 'mp4' : 'webm'
      const stamp = new Date().toISOString().replace(/[-:]/g, '').slice(0, 15)
      const secs = Math.round((Date.now() - started) / 100) / 10
      if (chunks.length) onDone(new File(chunks, `ekran_yozuvi_${stamp}.${ext}`, { type }), secs)
    }
    stream.getVideoTracks()[0]?.addEventListener('ended', () => r.state === 'recording' && r.stop()) // "Ulashishni to'xtatish"
    rec.current = r
    r.start(1000)
    started = Date.now()
    setSeconds(0)
    setState('recording')
    const t0 = Date.now()
    timer.current = setInterval(() => {
      const s = Math.floor((Date.now() - t0) / 1000)
      setSeconds(s)
      if (s >= MAX_RECORD_S && r.state === 'recording') r.stop()
    }, 500)
  }

  if (!supported)
    return <p className="text-xs text-slate-500">Bu brauzer ekranni yozishni qo'llamaydi (Chrome yoki Edge kerak).</p>

  return (
    <div className={`rounded-xl border p-4 ${highlight ? 'border-brand/50 bg-brand-bg' : 'border-slate-200 bg-slate-50'}`}>
      <div className="flex flex-wrap items-center gap-3">
        {state === 'idle' ? (
          <Button type="button" variant="ikkinchi" onClick={start}>
            ● Ekrandan yozib olish
          </Button>
        ) : (
          <Button type="button" onClick={() => rec.current?.stop()}>
            ■ To'xtatish ({duration(seconds)} / {duration(MAX_RECORD_S)})
          </Button>
        )}
        <p className="min-w-0 flex-1 basis-60 text-xs text-slate-600">
          {state === 'recording'
            ? 'Yozilmoqda: postni boshidan oxirigacha ijro eting, keyin «To\'xtatish».'
            : "Postni boshqa tabda oching, shu tugma bilan o'sha tabni ovozi bilan tanlang va videoni ijro eting (3 daqiqagacha). Yozuv odatiy video tahliliga yuboriladi."}
        </p>
      </div>
      {note && <p className="mt-2 text-xs font-medium text-amber-700">{note}</p>}
      {error && <p className="mt-2 text-xs text-qizil">{error}</p>}
    </div>
  )
}
