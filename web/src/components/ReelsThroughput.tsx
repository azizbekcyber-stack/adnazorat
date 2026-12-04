// Reels o'tkazuvchanligi (o'lchangan): bitta reels bosqichlari va hovuz hajmi bo'yicha "1 soatda N ta reels".
// Server: GET /api/benchmark/reels (scripts/reels_otkazuvchanlik.py -> models/reels_otkazuvchanlik.json).
import { useEffect, useState } from 'react'
import { request } from '../lib/api'
import { num, time } from '../lib/format'
import { Card, SectionTitle, Stat } from './ui'

interface Pool {
  hovuz: number
  reels: number
  devor_vaqti_s: number
  soatiga: number
  soatiga_yuklash_bilan: number
  xatolar: number
  narx_usd: number
}

interface Throughput {
  olchandi: string
  llm: string
  asr: string
  asr_qurilma: string
  reels: number
  ortacha_davomiylik_s: number
  bitta_reels_s: { ortacha: number; median: number }
  bosqichlar: Record<string, { ortacha_ms: number; median_ms: number; n: number }>
  yuklash: { n: number; ortacha_s: number; median_s: number; eng_kop_s: number; ortacha_mb: number } | null
  hovuzlar: Pool[]
}

// Bosqich nomlari (monitoring yo'li: tasnif -> tahlil -> bildirishnoma va dalil)
const STAGE: Record<string, string> = {
  tasnif: 'Tasnif (jami)',
  tasnif_muqova_ocr: '  muqova OCR',
  tasnif_asr_30s: '  birinchi 30 s nutq (ASR, eski o\'lchov)',
  tasnif_asr_nutq: '  nutq, butun video (ASR)',
  tasnif_llm: '  LLM tasnifi',
  tasnif_arzon_tekshiruv: '  arzon belgi tekshiruvi',
  tahlil: 'Tahlil (jami)',
  tahlil_kadrlar: '  kadrlar (FFmpeg)',
  tahlil_nutq: '  nutq (ASR)',
  tahlil_ocr: '  kadr matni (OCR)',
  tahlil_nutq_ocr_parallel: '  nutq + OCR birga (devor vaqti)',
  tahlil_asr_navbat: '  ASR navbatida kutish',
  tahlil_asr_til_aniqlash: '  ASR tilini aniqlash',
  tahlil_qismlar: '  reklama qismlari (LLM)',
  tahlil_tahlil: "  qoidalar va LLM qaror",
  tahlil_native: '  native integratsiya (LLM + vision)',
  tahlil_jami: '  pipeline jami',
  bildirishnoma_va_dalil: 'Bildirishnoma va dalil paketi',
}

export function ReelsThroughput() {
  const [t, setT] = useState<Throughput | null>(null)
  useEffect(() => {
    request<Throughput>('/api/benchmark/reels').then(setT, () => setT(null))
  }, [])
  if (!t) return null
  const best = [...t.hovuzlar].sort((a, b) => b.soatiga - a.soatiga)[0]
  const order = Object.keys(STAGE).filter((k) => t.bosqichlar[k])
  return (
    <Card className="space-y-4">
      <div>
        <SectionTitle>Reels o'tkazuvchanligi (o'lchangan)</SectionTitle>
        <p className="mt-1 text-sm text-slate-500">
          {t.reels} ta haqiqiy reels (o'rtacha {Math.round(t.ortacha_davomiylik_s)} s), to'liq kuzatuv yo'li, keshsiz · ASR{' '}
          {t.asr} ({t.asr_qurilma.toUpperCase()}) · LLM {t.llm} · {time(t.olchandi)}
        </p>
      </div>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="1 soatda (tahlil)" value={`${num(best.soatiga)} ta`} note={`hovuz ${best.hovuz}`} />
        <Stat label="1 soatda (yuklash bilan)" value={`${num(best.soatiga_yuklash_bilan)} ta`} note="o'lchangan yuklash qo'shilgan" />
        <Stat label="Bitta reels" value={`${t.bitta_reels_s.median} s`} note={`median (o'rtacha ${t.bitta_reels_s.ortacha} s)`} />
        <Stat
          label="Yuklash (Instagram CDN)"
          value={t.yuklash ? `${t.yuklash.median_s} s` : '—'}
          note={t.yuklash ? `median, ${t.yuklash.ortacha_mb} MB, eng ko'pi ${t.yuklash.eng_kop_s} s` : "o'lchanmadi"}
        />
      </div>
      <div className="grid items-start gap-4 lg:grid-cols-2">
        <table className="w-full text-sm">
          <thead className="text-xs text-slate-500 uppercase">
            <tr className="border-b border-slate-200">
              <th className="py-1.5 text-left font-semibold">Hovuz</th>
              <th className="py-1.5 text-right font-semibold">Devor vaqti</th>
              <th className="py-1.5 text-right font-semibold">1 soatda</th>
              <th className="py-1.5 text-right font-semibold">Yuklash bilan</th>
              <th className="py-1.5 text-right font-semibold">LLM narxi</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 tabular-nums">
            {t.hovuzlar.map((h) => (
              <tr key={h.hovuz}>
                <td className="py-1.5">{h.hovuz} ta video birga</td>
                <td className="py-1.5 text-right">{h.devor_vaqti_s} s</td>
                <td className="py-1.5 text-right font-semibold">{num(h.soatiga)}</td>
                <td className="py-1.5 text-right">{num(h.soatiga_yuklash_bilan)}</td>
                <td className="py-1.5 text-right">${h.narx_usd.toFixed(3)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <table className="w-full text-sm">
          <thead className="text-xs text-slate-500 uppercase">
            <tr className="border-b border-slate-200">
              <th className="py-1.5 text-left font-semibold">Bitta reels bosqichi (hovuz 1)</th>
              <th className="py-1.5 text-right font-semibold">Median</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 tabular-nums">
            {order.map((k) => (
              <tr key={k} className={STAGE[k].startsWith('  ') ? 'text-slate-500' : 'font-medium'}>
                <td className="py-1 whitespace-pre">{STAGE[k]}</td>
                <td className="py-1 text-right">{(t.bosqichlar[k].median_ms / 1000).toFixed(1)} s</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  )
}
