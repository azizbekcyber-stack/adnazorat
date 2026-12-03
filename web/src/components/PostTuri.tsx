// Post tasnifi: tur belgisi (Reklama / Noaniq / Oddiy), sabab va inspektor tugmalari ("Bu reklama" / "Bu oddiy post").
import { useState } from 'react'
import {
  amaldagiTur,
  POST_TURI,
  postTuriniOzgartir,
  REKLAMA_SHAKLI,
  type Platforma,
  type PostTuri,
  type Tasnif,
} from '../lib/kuzatuv'
import { Tugma } from './ui'

const KLASS: Record<PostTuri, string> = {
  reklama: 'bg-brand-bg text-brand ring-brand/30',
  noaniq: 'bg-amber-50 text-amber-800 ring-amber-300',
  oddiy: 'bg-slate-100 text-slate-600 ring-slate-300',
}

export function TurBelgisi({ tasnif, className = '' }: { tasnif?: Tasnif | null; className?: string }) {
  const tur = amaldagiTur(tasnif)
  if (!tasnif || !tur) return null
  const tuzatildi = tasnif.inspektor_turi && tasnif.inspektor_turi !== tasnif.turi
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-xs font-semibold ring-1 ${KLASS[tur]} ${className}`}
      title={tuzatildi ? `Model: ${POST_TURI[tasnif.turi]} · inspektor tuzatgan` : tasnif.sabab}
    >
      {POST_TURI[tur]}
      {tasnif.inspektor_turi && <span className="font-normal opacity-70">· inspektor</span>}
    </span>
  )
}

/** Sabab bir qatorda (kartalarda). */
export function TurSababi({ tasnif, className = '' }: { tasnif?: Tasnif | null; className?: string }) {
  if (!tasnif?.sabab) return null
  const shakl = tasnif.reklama_shakli ? REKLAMA_SHAKLI[tasnif.reklama_shakli] : null
  return (
    <p className={`text-xs text-slate-500 ${className}`}>
      {shakl && <span className="font-medium text-slate-600">{shakl}{tasnif.reklama_beruvchi ? ` (${tasnif.reklama_beruvchi})` : ''} · </span>}
      {tasnif.sabab}
    </p>
  )
}

/** Inspektor tugmalari. onOzgardi: yangi tur (sahifa o'z holatini yangilaydi). */
export function TurTugmalari({
  tasnif,
  post,
  onOzgardi,
  namuna = false,
}: {
  tasnif?: Tasnif | null
  post: { platforma: Platforma; kanal: string; post_id: string }
  onOzgardi?: (tur: 'reklama' | 'oddiy', tahlil: boolean) => void
  namuna?: boolean
}) {
  const [band, setBand] = useState<string | null>(null)
  const [xato, setXato] = useState<string | null>(null)
  const [xabar, setXabar] = useState<string | null>(null)
  const tur = amaldagiTur(tasnif)

  async function qoy(t: 'reklama' | 'oddiy') {
    setBand(t)
    setXato(null)
    setXabar(null)
    try {
      const r = await postTuriniOzgartir({ ...post, turi: t })
      setXabar(r.tahlil ? "Saqlandi. Post reklama sifatida tahlil qilinmoqda." : 'Saqlandi')
      onOzgardi?.(t, r.tahlil)
    } catch (e) {
      setXato(e instanceof Error ? e.message : String(e))
    } finally {
      setBand(null)
    }
  }

  if (namuna) return null
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Tugma tur={tur === 'reklama' ? 'asosiy' : 'ikkinchi'} className="px-3! py-1.5!" yuklanmoqda={band === 'reklama'}
        disabled={tasnif?.inspektor_turi === 'reklama'} onClick={() => qoy('reklama')}>
        Bu reklama
      </Tugma>
      <Tugma tur={tur === 'oddiy' ? 'asosiy' : 'ikkinchi'} className="px-3! py-1.5!" yuklanmoqda={band === 'oddiy'}
        disabled={tasnif?.inspektor_turi === 'oddiy'} onClick={() => qoy('oddiy')}>
        Bu oddiy post
      </Tugma>
      {xabar && <span className="text-xs text-yashil">{xabar}</span>}
      {xato && <span className="text-xs text-qizil">{xato}</span>}
    </div>
  )
}
