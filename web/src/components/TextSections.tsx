// Reklama matni uch bo'limda: 1) Post matni (caption, to'liq); 2) Nutq (~15 s paragraflar, dalil iqtiboslari sariq,
// bosilsa video shu vaqtga o'tadi); 3) Ekrandagi matn (OCR): yopiq, kadr vaqti bo'yicha, takror va shovqinsiz.
// 10+ xonali raqamlar niqoblanadi. Matn yoki rasm hisobotida: post matni (topilma parchalari belgilangan).
import { useMemo, useState, type ReactNode } from 'react'
import { duration } from '../lib/format'
import { maskNumbers } from '../lib/mask'
import type { Report } from '../lib/types'
import { HighlightedText } from './HighlightedText'
import { Chevron } from './ui'

interface Props {
  report: Report
  selected: string | null
  select: (id: string) => void
  evidence?: string[] // post tasnifining dalil iqtiboslari
  seek?: (s: number) => void // videoni shu soniyaga o'tkazish
}

export function TextSections({ report: r, selected, select, evidence = [], seek }: Props) {
  if (!r.video) {
    return (
      <Section title="Post matni">
        <HighlightedText report={r} selected={selected} select={select} />
      </Section>
    )
  }
  return (
    <div className="space-y-5">
      <Section title="Post matni">
        {r.dalil.izoh_matn?.trim() ? (
          <p className="break-words whitespace-pre-wrap text-slate-800">{maskNumbers(r.dalil.izoh_matn)}</p>
        ) : (
          <p className="text-sm text-slate-500">Post matni yo'q</p>
        )}
      </Section>
      <SpeechSection report={r} evidence={evidence} seek={seek} />
      <OcrSection report={r} seek={seek} />
    </div>
  )
}

function Section({ title, children, note }: { title: string; children: ReactNode; note?: ReactNode }) {
  return (
    <section>
      <div className="mb-1.5 flex items-baseline justify-between gap-2">
        <h3 className="text-xs font-semibold tracking-wide text-slate-500 uppercase">{title}</h3>
        {note && <span className="text-xs text-slate-400">{note}</span>}
      </div>
      {children}
    </section>
  )
}

/** Transkript segmentlari -> ~15 s paragraflar (server speech_paragraphs bilan bir xil). */
function paragraphs(segments: { boshlanish: number; tugash: number; matn: string }[], span = 15) {
  const out: { boshlanish: number; tugash: number; matn: string }[] = []
  for (const s of segments) {
    const text = s.matn.trim()
    if (!text) continue
    const last = out[out.length - 1]
    if (last && s.boshlanish - last.boshlanish < span) {
      last.matn += ' ' + text
      last.tugash = s.tugash
    } else out.push({ boshlanish: s.boshlanish, tugash: s.tugash, matn: text })
  }
  return out
}

/** Dalil iqtiboslari: topilma parchalari, reklama qismi da'volari, post tasnifi dalili (uzunlari birinchi). */
function quotes(r: Report, classification: string[]) {
  const q = [
    ...r.topilmalar.flatMap((t) => t.parchalar.map((p) => p.matn)),
    ...(r.video?.reklama_qismlari ?? []).flatMap((s) => s.davolar.filter((d) => d.tasdiqlandi).map((d) => d.iqtibos)),
    ...classification,
  ]
  return [...new Set(q.map((x) => x.trim()).filter((x) => x.length >= 3))].sort((a, b) => b.length - a.length)
}

function markQuotes(text: string, qq: string[]): { text: string; hit: boolean }[] {
  const low = text.toLowerCase()
  const spans: [number, number][] = []
  for (const q of qq) {
    const k = q.toLowerCase()
    let i = low.indexOf(k)
    while (i >= 0) {
      if (!spans.some(([a, b]) => a < i + k.length && i < b)) spans.push([i, i + k.length])
      i = low.indexOf(k, i + k.length)
    }
  }
  spans.sort((a, b) => a[0] - b[0])
  const out: { text: string; hit: boolean }[] = []
  let pos = 0
  for (const [a, b] of spans) {
    if (a > pos) out.push({ text: text.slice(pos, a), hit: false })
    out.push({ text: text.slice(a, b), hit: true })
    pos = b
  }
  if (pos < text.length) out.push({ text: text.slice(pos), hit: false })
  return out
}

function SpeechSection({ report: r, evidence, seek }: { report: Report; evidence: string[]; seek?: (s: number) => void }) {
  const paras = useMemo(() => paragraphs(r.video?.nutq?.segmentlar ?? []), [r])
  const qq = useMemo(() => quotes(r, evidence).map(maskNumbers), [r, evidence])
  return (
    <Section title="Nutq" note={r.video?.nutq?.til ? `til: ${r.video.nutq.til}` : undefined}>
      {paras.length === 0 ? (
        <p className="text-sm text-slate-500">Nutq yo'q yoki o'qilmadi</p>
      ) : (
        <div className="space-y-2">
          {paras.map((p) => (
            <p key={p.boshlanish} className="leading-relaxed text-slate-800">
              <button
                type="button"
                onClick={() => seek?.(p.boshlanish)}
                disabled={!seek}
                className="mr-2 rounded bg-slate-100 px-1.5 py-0.5 font-mono text-xs text-slate-600 hover:bg-slate-200 disabled:cursor-default"
                title={seek ? "Videoni shu joyga o'tkazish" : undefined}
              >
                {duration(p.boshlanish)}
              </button>
              {markQuotes(maskNumbers(p.matn), qq).map((b, i) =>
                b.hit ? (
                  <mark
                    key={i}
                    role={seek ? 'button' : undefined}
                    onClick={() => seek?.(p.boshlanish)}
                    className={`rounded bg-sariq-mark px-0.5 text-inherit ${seek ? 'cursor-pointer' : ''}`}
                  >
                    {b.text}
                  </mark>
                ) : (
                  <span key={i}>{b.text}</span>
                ),
              )}
            </p>
          ))}
        </div>
      )}
    </Section>
  )
}

const NOISE = /^[\p{P}\p{S}\s_]+$/u

function OcrSection({ report: r, seek }: { report: Report; seek?: (s: number) => void }) {
  const [open, setOpen] = useState(false)
  const groups = useMemo(() => {
    const seen = new Set<string>()
    const g = new Map<number, string[]>()
    for (const s of r.video?.satrlar ?? []) {
      const text = s.matn.trim()
      if (text.replace(/\s/g, '').length < 2 || NOISE.test(text)) continue
      const key = text.toLowerCase().replace(/\s+/g, ' ')
      if (seen.has(key)) continue
      seen.add(key)
      const t = Math.round(s.birinchi_vaqt_s * 10) / 10
      g.set(t, [...(g.get(t) ?? []), text])
    }
    return [...g.entries()].sort((a, b) => a[0] - b[0])
  }, [r])
  const total = groups.reduce((n, [, v]) => n + v.length, 0)
  return (
    <section>
      <button
        type="button"
        onClick={() => setOpen((x) => !x)}
        aria-expanded={open}
        className="flex w-full items-center justify-between gap-2 text-left"
      >
        <h3 className="text-xs font-semibold tracking-wide text-slate-500 uppercase">Ekrandagi matn (OCR)</h3>
        <span className="flex items-center gap-1 text-xs text-slate-400">
          {total} ta satr, {groups.length} ta kadr
          <Chevron open={open} className="size-4" />
        </span>
      </button>
      {open && (
        <ul className="mt-2 space-y-1.5 text-sm">
          {groups.length === 0 && <li className="text-slate-500">Ekranda matn topilmadi</li>}
          {groups.map(([t, lines]) => (
            <li key={t} className="flex gap-2">
              <button
                type="button"
                onClick={() => seek?.(t)}
                disabled={!seek}
                className="h-fit shrink-0 rounded bg-slate-100 px-1.5 py-0.5 font-mono text-xs text-slate-600 hover:bg-slate-200 disabled:cursor-default"
              >
                {duration(t)}
              </button>
              <span className="text-slate-700">{lines.map(maskNumbers).join(' · ')}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
