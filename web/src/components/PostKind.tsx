// Post tasnifi: tur belgisi (Reklama / Noaniq / Oddiy), sabab va inspektor tugmalari ("Bu reklama" / "Bu oddiy post").
import { useState } from 'react'
import {
  effectiveKind,
  POST_KIND,
  kindLabel,
  setPostKind,
  AD_FORMAT,
  type Platform,
  type PostKind,
  type Classification,
} from '../lib/monitoring'
import type { Severity } from '../lib/types'
import { Button } from './ui'

const KIND_CLASS: Record<PostKind, string> = {
  reklama: 'bg-brand-bg text-brand ring-brand/30',
  noaniq: 'bg-amber-50 text-amber-800 ring-amber-300',
  oddiy: 'bg-slate-100 text-slate-600 ring-slate-300',
  yashirin_reklama_ehtimoli: 'bg-purple-50 text-purple-800 ring-purple-300',
}

export function KindBadge({
  classification,
  level,
  className = '',
}: {
  classification?: Classification | null
  level?: Severity | null // tahlil darajasi: noaniq + QIZIL/SARIQ tushuntiriladi
  className?: string
}) {
  const kind = effectiveKind(classification)
  if (!classification || !kind) return null
  const corrected = classification.inspektor_turi && classification.inspektor_turi !== classification.turi
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-xs font-semibold ring-1 ${KIND_CLASS[kind]} ${className}`}
      title={
        corrected
          ? `Model: ${POST_KIND[classification.turi]} · inspektor tuzatgan`
          : classification.brend_qoidasi
            ? `${classification.sabab} (model: ${POST_KIND[classification.llm_asl?.turi ?? 'noaniq']})`
            : classification.sabab
      }
    >
      {kindLabel(kind, level)}
      {classification.brend_qoidasi && !classification.inspektor_turi && <span className="font-normal opacity-70">· brend</span>}
      {classification.inspektor_turi && <span className="font-normal opacity-70">· inspektor</span>}
    </span>
  )
}

/** Sabab bir qatorda (kartalarda). */
export function KindReason({ classification, className = '' }: { classification?: Classification | null; className?: string }) {
  if (!classification?.sabab) return null
  const format = classification.reklama_shakli ? AD_FORMAT[classification.reklama_shakli] : null
  return (
    <p className={`text-xs text-slate-500 ${className}`}>
      {format && <span className="font-medium text-slate-600">{format}{classification.reklama_beruvchi ? ` (${classification.reklama_beruvchi})` : ''} · </span>}
      {classification.sabab}
    </p>
  )
}

/** Inspektor tugmalari. onOzgardi: yangi tur (sahifa o'z holatini yangilaydi). */
export function KindButtons({
  classification,
  post,
  onChanged,
  sample = false,
}: {
  classification?: Classification | null
  post: { platforma: Platform; kanal: string; post_id: string }
  onChanged?: (kind: 'reklama' | 'oddiy', analyzed: boolean) => void
  sample?: boolean
}) {
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [message, setMessage] = useState<string | null>(null)
  const kind = effectiveKind(classification)

  async function apply(t: 'reklama' | 'oddiy') {
    setBusy(t)
    setError(null)
    setMessage(null)
    try {
      const r = await setPostKind({ ...post, turi: t })
      setMessage(r.tahlil ? "Saqlandi. Post reklama sifatida tahlil qilinmoqda." : 'Saqlandi')
      onChanged?.(t, r.tahlil)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(null)
    }
  }

  if (sample) return null
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Button variant={kind === 'reklama' ? 'asosiy' : 'ikkinchi'} className="px-3! py-1.5!" loading={busy === 'reklama'}
        disabled={classification?.inspektor_turi === 'reklama'} onClick={() => apply('reklama')}>
        Bu reklama
      </Button>
      <Button variant={kind === 'oddiy' ? 'asosiy' : 'ikkinchi'} className="px-3! py-1.5!" loading={busy === 'oddiy'}
        disabled={classification?.inspektor_turi === 'oddiy'} onClick={() => apply('oddiy')}>
        Bu oddiy post
      </Button>
      {message && <span className="text-xs text-yashil">{message}</span>}
      {error && <span className="text-xs text-qizil">{error}</span>}
    </div>
  )
}
