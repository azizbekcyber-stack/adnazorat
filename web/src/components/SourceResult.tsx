// Bitta manbaning tekshiruv natijasi: sarlavha, 6 sanoq kartasi, postlar ro'yxati (QIZIL → SARIQ → noaniq → oddiy,
// Tafsilot va Asl post havolalari). Havola tekshiruvi ham, Ommaviy tekshiruvning har manbasi ham shu komponentda.
import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { relativeTime, time } from '../lib/format'
import type { LinkCheckRow } from '../lib/linkCheck'
import { kindLabel } from '../lib/monitoring'
import { maskNumbers } from '../lib/mask'
import { PlatformIcon } from './Platform'
import { SeverityBadge } from './SeverityBadge'
import { Card, SectionTitle, Stat } from './ui'

export interface SixCounts {
  tekshirildi: number
  reklama: number
  noaniq: number
  oddiy: number
  QIZIL: number
  SARIQ: number
  xato?: number
  keshdan?: number
  avval_korilgan?: number
  natijasiz?: number
  yashirin_ehtimol?: number
}

const KIND_CLASS: Record<string, string> = {
  reklama: 'bg-brand-bg text-brand ring-brand/30',
  noaniq: 'bg-amber-50 text-amber-800 ring-amber-300',
  oddiy: 'bg-slate-100 text-slate-600 ring-slate-300',
  yashirin_reklama_ehtimoli: 'bg-purple-50 text-purple-800 ring-purple-300',
}

const CHECK_KIND: Record<string, string> = { havola: 'Havola tekshiruvi', ommaviy: 'Ommaviy tekshiruv', kuzatuv: 'kuzatuv' }

export function SourceResult({
  platform,
  title,
  subtitle,
  actions,
  counts,
  rows,
}: {
  platform?: 'telegram' | 'instagram'
  title: ReactNode
  subtitle?: ReactNode
  actions?: ReactNode
  counts?: SixCounts | null
  rows: LinkCheckRow[]
}) {
  const s = counts
  const notes = s
    ? [
        s.avval_korilgan ? `${s.avval_korilgan} tasi avval tahlil qilingan` : '',
        s.natijasiz ? `${s.natijasiz} tasining natijasi saqlanmagan` : '',
        s.keshdan ? `${s.keshdan} ta keshdan` : '',
        s.xato ? `${s.xato} ta xato` : '',
      ].filter(Boolean)
    : []
  return (
    <div className="space-y-4">
      <Card>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h2 className="flex items-center gap-2 text-xl font-bold">
              {platform && <PlatformIcon platform={platform} className="size-5 text-slate-500" />}
              {title}
            </h2>
            {subtitle && <p className="mt-1 text-sm text-slate-500">{subtitle}</p>}
          </div>
          {actions}
        </div>
      </Card>

      {s && (
        <div className="grid grid-cols-3 gap-3 sm:grid-cols-6">
          <Stat label="Tekshirildi" value={s.tekshirildi} note={notes.join(' · ') || undefined} />
          <Stat
            label="Reklama"
            value={s.reklama}
            note={s.yashirin_ehtimol ? `+${s.yashirin_ehtimol} ta yashirin reklama ehtimoli` : undefined}
          />
          <Stat label="Noaniq" value={s.noaniq} />
          <Stat label="Oddiy" value={s.oddiy} />
          <Stat label="QIZIL" value={s.QIZIL} emphasis={s.QIZIL ? 'border-qizil/50 bg-qizil-bg' : undefined} />
          <Stat label="SARIQ" value={s.SARIQ} emphasis={s.SARIQ ? 'border-sariq/50 bg-sariq-bg' : undefined} />
        </div>
      )}

      <Card className="p-0! sm:p-0!">
        <div className="border-b border-slate-100 px-5 py-4">
          <SectionTitle>Postlar: avval QIZIL, keyin SARIQ, noaniq, oddiy</SectionTitle>
        </div>
        {rows.length === 0 ? (
          <p className="px-5 py-4 text-sm text-slate-500">Post yo'q.</p>
        ) : (
          <ul className="divide-y divide-slate-100">
            {rows.map((p) => (
              <PostRow key={p.post_id} p={p} />
            ))}
          </ul>
        )}
      </Card>
    </div>
  )
}

function PostRow({ p }: { p: LinkCheckRow }) {
  const level = p.daraja && p.daraja !== 'YASHIL' && p.tur !== 'yashirin_reklama_ehtimoli' ? p.daraja : null // ehtimol: darajasiz
  return (
    <li className="flex flex-wrap items-start gap-3 px-5 py-3.5">
      <div className="flex w-36 shrink-0 flex-col items-start gap-1">
        {level ? <SeverityBadge severity={level} /> : <RowStatus p={p} />}
        {level && <KindTag kind={p.tur} level={level} />}
      </div>
      <div className="min-w-0 flex-1 basis-60 space-y-1 text-sm">
        <div className="font-medium text-slate-900">
          {p.holat === 'xato'
            ? 'Post tekshirilmadi'
            : p.holat === 'natijasiz'
              ? "Avval ko'rilgan, natija saqlanmagan"
              : (p.sarlavha ?? (p.tur === 'oddiy' ? 'Reklama emas' : 'Qoida buzilishi belgisi topilmadi'))}
        </div>
        {(p.sabab || p.xato) && <p className="text-xs text-slate-500">{p.xato ?? p.sabab}</p>}
        {p.llm_asl && !p.sabab?.includes('Model javobi') && <p className="text-xs text-slate-400">Model javobi: {p.llm_asl.turi} (qoida bo'yicha o'zgartirildi)</p>}
        {p.matn_boshi && <p className="line-clamp-2 text-xs text-slate-600">{maskNumbers(p.matn_boshi)}</p>}
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-400">
          {p.sana && <span>{relativeTime(p.sana)}</span>}
          {p.tahlil_turi && <AnalysisKind k={p.tahlil_turi} />}
          {p.keshdan && <span>avval tekshirilgan (keshdan)</span>}
          {p.avval && p.holat !== 'natijasiz' && <PreviousTag a={p.avval} />}
          {p.bildirishnoma && (
            <Link to={`/kuzatuv/${p.bildirishnoma}`} className="font-medium text-brand hover:underline">
              Bildirishnoma →
            </Link>
          )}
        </div>
      </div>
      <div className="flex shrink-0 flex-col items-end gap-1 text-sm">
        {p.hisobot && (
          <Link to={`/natija/${p.hisobot}`} className="font-semibold text-brand hover:underline">
            Tafsilot →
          </Link>
        )}
        {p.havola && (
          <a href={p.havola} target="_blank" rel="noreferrer" className="text-xs text-slate-500 hover:text-brand hover:underline">
            Asl post ↗
          </a>
        )}
      </div>
    </li>
  )
}

/** "avval tahlil qilingan · sana · qaysi tekshiruvda" */
function PreviousTag({ a }: { a: NonNullable<LinkCheckRow['avval']> }) {
  const where = a.tekshiruv_turi ? CHECK_KIND[a.tekshiruv_turi] : null
  return (
    <span className="rounded bg-slate-100 px-1.5 py-0.5 text-slate-600">
      avval tahlil qilingan
      {a.sana && ` · ${time(a.sana)}`}
      {where && (
        <>
          {' · '}
          {a.tekshiruv && a.tekshiruv_turi !== 'kuzatuv' ? (
            <Link to={`/tekshiruv/${a.tekshiruv}`} className="text-brand hover:underline">
              {where} #{a.tekshiruv}
            </Link>
          ) : (
            where
          )}
        </>
      )}
    </span>
  )
}

export function RowStatus({ p }: { p: LinkCheckRow }) {
  if (p.holat === 'xato')
    return (
      <span className="shrink-0 rounded bg-qizil-bg px-2 py-0.5 text-xs font-semibold text-qizil" title={p.xato}>
        xato
      </span>
    )
  if (p.holat === 'natijasiz') return <span className="shrink-0 rounded bg-slate-100 px-2 py-0.5 text-xs text-slate-500">natija yo'q</span>
  if (p.holat === 'tayyor') return <KindTag kind={p.tur} />
  return <span className="shrink-0 text-xs text-slate-400">{p.holat === 'ishlamoqda' ? 'ishlanmoqda…' : 'navbatda'}</span>
}

function KindTag({ kind, level }: { kind?: string; level?: LinkCheckRow['daraja'] }) {
  if (!kind) return null
  return (
    <span className={`shrink-0 rounded-md px-2 py-0.5 text-xs font-semibold ring-1 ${KIND_CLASS[kind]}`}>
      {kindLabel(kind as 'reklama' | 'noaniq' | 'oddiy' | 'yashirin_reklama_ehtimoli', level)}
    </span>
  )
}

const KIND_TEXT: Record<NonNullable<LinkCheckRow['tahlil_turi']>, string> = {
  video: "to'liq video",
  matn_muqova: 'faqat matn va muqova',
  rasm: 'rasm va matn',
  matn: 'faqat matn',
  tasnif: "faqat tasnif (to'liq tahlil qilinmadi)",
}

/** "Tahlil turi": video kadr va nutq bilan tekshirildimi, yoki Instagram faylni bermagani uchun faqat matn va muqova. */
function AnalysisKind({ k }: { k: NonNullable<LinkCheckRow['tahlil_turi']> }) {
  return (
    <span
      className={`rounded px-1.5 py-0.5 font-medium ${k === 'matn_muqova' ? 'bg-amber-50 text-amber-800 ring-1 ring-amber-200' : 'bg-slate-100 text-slate-600'}`}
      title={
        k === 'matn_muqova'
          ? 'Instagram video faylni bermadi yoki yuklanmadi: kadr va nutq tekshirilmadi'
          : k === 'tasnif'
            ? "Post caption, muqova, nutq va 4 kadr bo'yicha «oddiy» deb tasniflandi: to'liq tahlil (kadrlar, qoidalar) ishlamadi"
            : undefined
      }
    >
      Tahlil turi: {KIND_TEXT[k]}
    </span>
  )
}
