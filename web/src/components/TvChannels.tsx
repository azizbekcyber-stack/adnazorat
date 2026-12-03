// Televizor kanallari: jonli efir kuzatuvi (backend: app/tv.py, /api/tv/*).
// Kanal oqimi 60 s bo'laklarga bo'linadi, har bo'lak efir vaqti bilan tekshiriladi; qonunbuzarlik bo'lsa klip
// kesiladi va bildirishnoma Navbat → Televizor ga tushadi. O'zgartirish ADMIN_TOKEN bilan (Manbalar kaliti).
import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router'
import { getAdmin, saveAdmin } from '../lib/monitoring'
import { Card, INPUT } from './ui'

interface TvChannel {
  id: string
  nom: string
  manba: string
  faol: boolean
  ishlayapti: boolean
  turi: 'oqim' | 'youtube' | 'simulyatsiya' | null
  oxirgi_bolak: { fayl: string; boshlanish: string; daraja: string | null; hisobot_id: string | null } | null
  tahlil_qilingan: number
  qoidabuzarlik: number
  tashlab_ketilgan: number
  navbatda: number
  xatolar: { vaqt: string; xato: string }[]
  bolak_s: number
}

const SOURCE_KIND: Record<string, string> = { oqim: 'Jonli oqim', youtube: 'YouTube jonli', simulyatsiya: 'Simulyatsiya' }
const LEVEL_CLASS: Record<string, string> = {
  QIZIL: 'bg-red-100 text-red-700',
  SARIQ: 'bg-amber-100 text-amber-800',
  YASHIL: 'bg-emerald-100 text-emerald-700',
}

async function tvRequest(url: string, method: string, body?: unknown): Promise<unknown> {
  const { key, name } = getAdmin()
  const res = await fetch(url, {
    method,
    headers: {
      'Content-Type': 'application/json',
      ...(key ? { Authorization: `Bearer ${key}` } : {}),
      ...(name ? { 'X-Admin-Ism': encodeURIComponent(name) } : {}),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  let data: unknown = null
  try {
    data = await res.json()
  } catch {
    /* javob JSON emas */
  }
  if (!res.ok) {
    const d = (data as { detail?: unknown } | null)?.detail
    const err = new Error(typeof d === 'string' ? d : `Server xatosi (${res.status})`) as Error & { status?: number }
    err.status = res.status
    throw err
  }
  return data
}

function clock(iso: string | null | undefined): string {
  return iso && iso.length >= 16 ? iso.slice(11, 16) : '—'
}

export function TvChannels() {
  const [channels, setChannels] = useState<TvChannel[] | null>(null)
  const [nom, setNom] = useState('')
  const [manba, setManba] = useState('')
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [needKey, setNeedKey] = useState(false)
  const [key, setKey] = useState(getAdmin().key)

  const load = useCallback(async () => {
    try {
      const r = (await tvRequest('/api/tv/channels', 'GET')) as { kanallar: TvChannel[] }
      setChannels(r.kanallar)
    } catch {
      setChannels((c) => c ?? [])
    }
  }, [])

  useEffect(() => {
    void load()
    const t = window.setInterval(() => void load(), 5000)
    return () => window.clearInterval(t)
  }, [load])

  async function act(id: string, run: () => Promise<unknown>) {
    setBusy(id)
    setError(null)
    try {
      await run()
      setNeedKey(false)
      await load()
    } catch (e) {
      const err = e as Error & { status?: number }
      if (err.status === 401) setNeedKey(true)
      setError(err.message)
    } finally {
      setBusy(null)
    }
  }

  const add = () =>
    act('yangi', async () => {
      await tvRequest('/api/tv/channels', 'POST', { nom: nom.trim(), manba: manba.trim() })
      setNom('')
      setManba('')
    })

  return (
    <Card className="p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold">Televizor kanallari (jonli efir)</h2>
          <p className="mt-1 text-sm text-slate-600">
            Efir 60 soniyalik bo'laklarda tekshiriladi: kadrlar (OCR), diktor nutqi va efir vaqti (pivo 39-m., energetik
            ichimlik 37-m.). Qonunbuzarlikda klip kesiladi va{' '}
            <Link to="/kuzatuv?platforma=tv" className="text-brand hover:underline">
              Navbat → Televizor
            </Link>{' '}
            ga tushadi.
          </p>
        </div>
      </div>

      <div className="mt-4 flex flex-wrap gap-2">
        <input
          className={`${INPUT} w-48`}
          placeholder="Kanal nomi"
          value={nom}
          onChange={(e) => setNom(e.target.value)}
        />
        <input
          className={`${INPUT} min-w-[18rem] flex-1`}
          placeholder="Oqim manzili (https://…/index.m3u8), YouTube jonli havola yoki data/demo/fayl.mp4"
          value={manba}
          onChange={(e) => setManba(e.target.value)}
        />
        <button
          type="button"
          disabled={busy !== null || nom.trim().length < 2 || manba.trim().length < 3}
          onClick={add}
          className="rounded-lg bg-brand px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
        >
          Kanal qo'shish
        </button>
      </div>

      {needKey && (
        <div className="mt-3 flex flex-wrap items-center gap-2 rounded-lg bg-amber-50 p-3 text-sm">
          <span>Admin kaliti kerak:</span>
          <input type="password" className={`${INPUT} w-64`} value={key} onChange={(e) => setKey(e.target.value)} />
          <button
            type="button"
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-semibold"
            onClick={() => {
              saveAdmin(key, getAdmin().name)
              setNeedKey(false)
              setError(null)
            }}
          >
            Saqlash
          </button>
        </div>
      )}
      {error && !needKey && <p className="mt-3 text-sm text-red-700">{error}</p>}

      <div className="mt-5 overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
            <tr>
              <th className="py-2 pr-3">Kanal</th>
              <th className="py-2 pr-3">Holat</th>
              <th className="py-2 pr-3">Oxirgi bo'lak</th>
              <th className="py-2 pr-3">Tekshirildi</th>
              <th className="py-2 pr-3">Qoidabuzarlik</th>
              <th className="py-2 pr-3">Xato</th>
              <th className="py-2" />
            </tr>
          </thead>
          <tbody>
            {channels === null && (
              <tr>
                <td colSpan={7} className="py-4 text-slate-500">
                  Yuklanmoqda…
                </td>
              </tr>
            )}
            {channels?.length === 0 && (
              <tr>
                <td colSpan={7} className="py-4 text-slate-500">
                  Hali kanal qo'shilmagan.
                </td>
              </tr>
            )}
            {channels?.map((c) => {
              const live = c.faol && c.ishlayapti
              const last = c.oxirgi_bolak
              const err = c.xatolar[c.xatolar.length - 1]
              return (
                <tr key={c.id} className="border-b border-slate-100 align-top">
                  <td className="py-3 pr-3">
                    <div className="font-semibold">{c.nom}</div>
                    <div className="max-w-[22rem] truncate text-xs text-slate-500" title={c.manba}>
                      {c.turi ? `${SOURCE_KIND[c.turi] ?? c.turi} · ` : ''}
                      {c.manba}
                    </div>
                  </td>
                  <td className="py-3 pr-3">
                    {live ? (
                      <span className="inline-flex items-center gap-1.5 rounded-full bg-red-50 px-2.5 py-1 text-xs font-semibold text-red-700">
                        <span className="size-2 animate-pulse rounded-full bg-red-600" /> Efirda
                      </span>
                    ) : c.faol ? (
                      <span className="rounded-full bg-amber-50 px-2.5 py-1 text-xs font-semibold text-amber-800">Ulanmoqda…</span>
                    ) : (
                      <span className="rounded-full bg-slate-100 px-2.5 py-1 text-xs font-semibold text-slate-600">To'xtatilgan</span>
                    )}
                    {c.navbatda > 0 && <div className="mt-1 text-xs text-slate-500">navbatda: {c.navbatda}</div>}
                  </td>
                  <td className="py-3 pr-3">
                    {last ? (
                      <span className="inline-flex items-center gap-2">
                        <span>{clock(last.boshlanish)}</span>
                        {last.daraja && (
                          <span className={`rounded px-1.5 py-0.5 text-xs font-semibold ${LEVEL_CLASS[last.daraja] ?? ''}`}>
                            {last.daraja}
                          </span>
                        )}
                      </span>
                    ) : (
                      '—'
                    )}
                  </td>
                  <td className="py-3 pr-3">{c.tahlil_qilingan} ta bo'lak</td>
                  <td className="py-3 pr-3">
                    {c.qoidabuzarlik > 0 ? (
                      <Link to="/kuzatuv?platforma=tv" className="font-semibold text-red-700 hover:underline">
                        {c.qoidabuzarlik} ta klip
                      </Link>
                    ) : (
                      '0'
                    )}
                  </td>
                  <td className="max-w-[14rem] py-3 pr-3 text-xs text-slate-500" title={err?.xato}>
                    {err ? <span className="line-clamp-2">{err.xato}</span> : '—'}
                  </td>
                  <td className="py-3 text-right">
                    <button
                      type="button"
                      disabled={busy !== null}
                      onClick={() =>
                        act(c.id, () =>
                          tvRequest(`/api/tv/channels/${encodeURIComponent(c.id)}${c.faol ? '' : '/start'}`, c.faol ? 'DELETE' : 'POST'),
                        )
                      }
                      className={`rounded-lg px-3 py-1.5 text-sm font-semibold disabled:opacity-50 ${
                        c.faol ? 'border border-slate-300 bg-white text-slate-700' : 'bg-brand text-white'
                      }`}
                    >
                      {busy === c.id ? '…' : c.faol ? "To'xtatish" : 'Yoqish'}
                    </button>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </Card>
  )
}
