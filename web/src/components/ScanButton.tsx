// "Manbalarni tekshirish" tugmasi: har faol manbadan eng so'nggi 1 ta post (oldin tekshirilgani qayta tekshirilmaydi).
// Tekshiruv fonda ketadi; tugma jarayonni ko'rsatadi (3/10 · instagram/akkaunt) va tugaganda natijani aytadi.
import { useEffect, useRef, useState } from 'react'
import { getMonitoringStatus, startScan, stopScan, type MonitoringStatus } from '../lib/monitoring'
import { Button } from './ui'

export function ScanButton({ className = '' }: { className?: string }) {
  const [status, setStatus] = useState<MonitoringStatus | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [pressed, setPressed] = useState(false) // shu sahifada bosilgan tekshiruv: tugaganda natijani ko'rsatamiz
  const [result, setResult] = useState<string | null>(null)
  const previous = useRef(false)

  const inProgress = !!status?.tekshirilmoqda

  useEffect(() => {
    let cancelled = false
    const load = () =>
      getMonitoringStatus()
        .then((h) => !cancelled && setStatus(h))
        .catch(() => {})
    load()
    const t = setInterval(load, inProgress ? 3000 : 30_000) // ketayotganda tez-tez
    return () => {
      cancelled = true
      clearInterval(t)
    }
  }, [inProgress])

  // ketayotgandan tugaganga o'tdi: shu sahifadan boshlangan bo'lsa natijani ko'rsatamiz
  useEffect(() => {
    if (previous.current && !inProgress && pressed && status?.oxirgi_natija) {
      const n = status.oxirgi_natija
      const text =
        n.yangi_postlar === 0
          ? "yangi post yo'q: so'nggi postlar oldin tekshirilgan"
          : `${n.yangi_postlar} ta yangi post, ${n.tahlil} tasi tahlil qilindi, ${n.bildirishnoma} ta bildirishnoma`
      setResult(status.jarayon?.toxtatildi ? `To'xtatildi: ${text}` : text.charAt(0).toUpperCase() + text.slice(1))
      setPressed(false)
    }
    previous.current = inProgress
  }, [inProgress, pressed, status])

  async function onDown() {
    setError(null)
    setResult(null)
    try {
      await startScan(1)
      setPressed(true)
      setStatus((h) => (h ? { ...h, tekshirilmoqda: true } : h))
      previous.current = true
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    }
  }

  async function stop() {
    setError(null)
    try {
      await stopScan()
      setPressed(true) // tugaganda "To'xtatildi: ..." ko'rsatilsin
      setStatus((h) => (h?.jarayon ? { ...h, jarayon: { ...h.jarayon, toxtatilmoqda: true } } : h))
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    }
  }

  const j = status?.jarayon
  return (
    <div className={`flex flex-col items-end gap-1 ${className}`}>
      <div className="flex items-center gap-2">
        <Button onClick={onDown} loading={inProgress} disabled={status === null} title="Har faol manbadan eng so'nggi 1 ta post. Oldin tekshirilgan post qayta tekshirilmaydi.">
          {inProgress ? `Tekshirilmoqda${j && j.jami ? ` ${j.tayyor}/${j.jami}` : ''}` : 'Manbalarni tekshirish'}
        </Button>
        {inProgress && (
          <Button
            variant="ikkinchi"
            onClick={stop}
            disabled={!!j?.toxtatilmoqda}
            title="Hozir tahlil qilinayotgan post tugaydi, qolgan manbalar keyingi tekshiruvda"
          >
            {j?.toxtatilmoqda ? "To'xtatilmoqda…" : "To'xtatish"}
          </Button>
        )}
      </div>
      {inProgress && j?.joriy && <span className="max-w-64 truncate text-xs text-slate-500">{j.joriy}</span>}
      {!inProgress && result && <span className="text-xs text-yashil">{result}</span>}
      {error && <span className="text-xs text-qizil">{error}</span>}
    </div>
  )
}
