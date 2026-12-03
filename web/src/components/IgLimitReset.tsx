// "Cheklovni tiklash": admin Instagram API backoff'ini qo'lda bekor qiladi (audit logga yoziladi). Meta haqiqatan
// cheklagan bo'lsa, keyingi so'rovning javobi cheklovni yana qo'yadi.
import { useState } from 'react'
import { resetIgLimit } from '../lib/monitoring'

export function IgLimitReset({ onDone }: { onDone?: () => void }) {
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<string | null>(null)
  async function run() {
    setBusy(true)
    setMsg(null)
    try {
      await resetIgLimit()
      setMsg("Cheklov tiklandi: keyingi tekshiruv so'rov yuboradi (audit logga yozildi).")
      onDone?.()
    } catch (e) {
      setMsg(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }
  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      <button
        type="button"
        onClick={run}
        disabled={busy}
        className="rounded-md border border-amber-300 bg-white px-2 py-0.5 text-xs font-semibold text-amber-900 hover:bg-amber-100 disabled:opacity-50"
      >
        {busy ? 'Tiklanmoqda…' : 'Cheklovni tiklash'}
      </button>
      {msg && <span className="text-xs">{msg}</span>}
    </span>
  )
}
