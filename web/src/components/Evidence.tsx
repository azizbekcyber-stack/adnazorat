// Video bildirishnomaning dalil paketi: qoidabuzarlik oralig'i +-3 s klip, asl video, kalit kadrlar, transkript,
// caption, manifest.json (har faylning SHA-256). Post o'chirilsa ham qoladi. ZIP: GET .../dalil.zip (xesh tekshiriladi).
import { useState } from 'react'
import { bytes, duration, time } from '../lib/format'
import { DELETED_NOTE, evidenceZip, type Alert } from '../lib/monitoring'
import { Card, SectionTitle } from './ui'

export function DeletedBadge({ className = '' }: { className?: string }) {
  return (
    <span className={`inline-flex items-center rounded-md bg-slate-900 px-2 py-0.5 text-xs font-semibold text-white ${className}`}>
      {DELETED_NOTE}
    </span>
  )
}

export function EvidenceCard({ b }: { b: Alert }) {
  const p = b.dalil_paketi
  const [open, setOpen] = useState(false)
  if (!p && b.hisobot.kirish_turi !== 'video') return null
  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <SectionTitle>Dalil paketi</SectionTitle>
        {b.asl_post?.holat === 'ochirilgan' && <DeletedBadge />}
      </div>
      {p?.xato ? (
        <p className="mt-2 text-sm text-qizil">Paket yaratilmadi: {p.xato}</p>
      ) : p?.oraliq_s ? (
        <div className="mt-2 space-y-1 text-sm text-slate-600">
          <div>
            Qoidabuzarlik:{' '}
            <b className="font-mono">
              {(p.oraliqlar_s ?? [p.oraliq_s]).map(([a, z]) => `${duration(a)}–${duration(z)}`).join(', ')}
            </b>{' '}
            · klip{' '}
            <span className="font-mono">
              {duration(p.klip_oraliq_s![0])}–{duration(p.klip_oraliq_s![1])}
            </span>{' '}
            (±3 s)
          </div>
          {p.olingan_vaqt_utc && <div>Olingan: {time(p.olingan_vaqt_utc)} (UTC: {p.olingan_vaqt_utc.slice(0, 19)})</div>}
          {p.asl_video && (
            <div>
              Asl video: {bytes(p.asl_video.bayt)} · {p.asl_video.saqlandi ? 'saqlangan' : (p.asl_video.izoh ?? 'saqlanmagan')}
            </div>
          )}
          <button type="button" onClick={() => setOpen(!open)} className="text-xs font-medium text-brand hover:underline">
            {open ? 'Fayllarni yashirish' : `${p.fayllar?.length ?? 0} ta fayl va SHA-256 xeshlari`}
          </button>
          {open && (
            <ul className="mt-1 space-y-0.5 text-xs">
              {p.fayllar?.map((f) => (
                <li key={f.nom} className="flex gap-2">
                  <span className="min-w-0 flex-1 truncate">{f.nom}</span>
                  <span className="font-mono text-slate-400" title={f.sha256}>
                    {f.sha256.slice(0, 12)}…
                  </span>
                </li>
              ))}
              {p.manifest_sha256 && (
                <li className="flex gap-2 font-medium">
                  <span className="flex-1">manifest.json</span>
                  <span className="font-mono text-slate-400" title={p.manifest_sha256}>
                    {p.manifest_sha256.slice(0, 12)}…
                  </span>
                </li>
              )}
            </ul>
          )}
        </div>
      ) : (
        <p className="mt-2 text-sm text-slate-500">Paket hali yaratilmagan: yuklab olishda yaratiladi.</p>
      )}
      {!p?.xato && (
        <a
          href={evidenceZip(b.id)}
          className="mt-3 inline-flex rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-semibold hover:bg-slate-50"
        >
          Dalil paketini yuklab olish (ZIP)
        </a>
      )}
    </Card>
  )
}
