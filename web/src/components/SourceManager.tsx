// Kuzatiladigan manbalarni boshqarish: qo'shish, yoqish/o'chirish, izoh, til. Serverda ADMIN_TOKEN bo'lmasa (demo)
// kalitsiz; bo'lsa, kalit maydoni server 401 qaytarganda ochiladi. Har amal serverda audit logga yoziladi. Manba butunlay o'chirilmaydi: faolsizlantiriladi, tarixi qoladi.
import { Link } from 'react-router'
import { useState, type FormEvent } from 'react'
import { relativeTime, shortNumber } from '../lib/format'
import {
  getAdmin,
  saveAdmin,
  SOURCE_LANGUAGE,
  SOURCE_KIND,
  addSource,
  updateSource,
  PLATFORM,
  type MonitoringSource,
  type SourceLanguage,
  type SourceKind,
} from '../lib/monitoring'
import { PlatformIcon } from './Platform'
import { ScanButton } from './ScanButton'
import { BulkCheckDialog } from './BulkCheckDialog'
import { Card, INPUT, Button } from './ui'

type Pf = 'telegram' | 'instagram'

export function SourceManager({ sources, sample }: { sources: MonitoringSource[]; sample: boolean }) {
  const [admin, setAdmin] = useState(getAdmin())
  const [keyOpen, setKeyOpen] = useState(false) // server kalit so'rasagina (401) ochiladi
  const [platform, setPlatform] = useState<Pf>('telegram')
  const [username, setUsername] = useState('')
  const [note, setNote] = useState('')
  const [lang, setLang] = useState<SourceLanguage>('aralash')
  const [sourceKind, setSourceKind] = useState<SourceKind>('bloger')
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<{ text: string; warn?: string | null } | null>(null)
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [bulkIds, setBulkIds] = useState<string[] | null>(null) // ommaviy tekshiruv oynasi

  if (sample) {
    return (
      <p className="text-sm text-slate-500">
        Manbalarni qo'shish va o'chirish server ulanganda ishlaydi (hozir namuna ma'lumot ko'rsatilmoqda).
      </p>
    )
  }

  const list = sources.filter((m) => m.username) // server registridagilar

  function showError(err: unknown) {
    const text = err instanceof Error ? err.message : String(err)
    setError(text)
    if (text.includes('Admin kaliti')) setKeyOpen(true) // serverda ADMIN_TOKEN bor: kalit kiritilsin
  }
  const order = [...list].sort((a, b) => Number(b.faol) - Number(a.faol) || a.nomi.localeCompare(b.nomi))

  async function add(e: FormEvent) {
    e.preventDefault()
    if (!username.trim()) return
    setBusy('qosh')
    setError(null)
    setResult(null)
    try {
      const r = await addSource({ platforma: platform, username: username.trim(), izoh: note.trim() || undefined, til: lang, turi: sourceKind })
      const m = r.manba
      const confirmed =
        m.platforma === 'instagram'
          ? `${m.nomi} (@${m.username})${m.auditoriya != null ? ` · ${shortNumber(m.auditoriya)} obunachi` : ''}`
          : `${m.nomi} (@${m.username})${m.auditoriya != null ? ` · ${shortNumber(m.auditoriya)} obunachi` : ''}`
      setResult({ text: `Qo'shildi: ${confirmed}`, warn: r.ogohlantirish })
      setUsername('')
      setNote('')
      setLang('aralash')
      setSourceKind('bloger')
    } catch (err) {
      showError(err)
    } finally {
      setBusy(null)
    }
  }

  async function activate(m: MonitoringSource, active: boolean) {
    const question = active
      ? `${m.nomi} (@${m.username}) yana kuzatilsinmi?`
      : `${m.nomi} (@${m.username}) kuzatuvdan chiqarilsinmi?\nManba o'chirilmaydi: eski bildirishnomalar va dalillar saqlanib qoladi.`
    if (!window.confirm(question)) return
    setBusy(m.id)
    setError(null)
    try {
      await updateSource(m.id, { faol: active })
    } catch (err) {
      showError(err)
    } finally {
      setBusy(null)
    }
  }

  async function changeSourceKind(m: MonitoringSource, fresh: SourceKind) {
    setBusy(m.id)
    setError(null)
    try {
      await updateSource(m.id, { turi: fresh })
    } catch (err) {
      showError(err)
    } finally {
      setBusy(null)
    }
  }

  const kindOptions = Object.entries(SOURCE_KIND).map(([k, v]) => (
    <option key={k} value={k}>
      {v}
    </option>
  ))

  async function applyLang(m: MonitoringSource, fresh: SourceLanguage) {
    setBusy(m.id)
    setError(null)
    try {
      await updateSource(m.id, { til: fresh })
    } catch (err) {
      showError(err)
    } finally {
      setBusy(null)
    }
  }

  const langOptions = Object.entries(SOURCE_LANGUAGE).map(([k, v]) => (
    <option key={k} value={k}>
      {v}
    </option>
  ))

  return (
    <Card className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="font-semibold text-slate-900">Manbalarni boshqarish</h2>
          <p className="text-sm text-slate-500">Qo'shilgan manba keyingi tekshiruvdan boshlab kuzatiladi. Har amal audit logga yoziladi.</p>
        </div>
        <div className="flex flex-wrap items-start gap-2">
          <ScanButton />
          <Button variant="oddiy" onClick={() => setKeyOpen((x) => !x)}>
            {admin.name ? `Inspektor: ${admin.name}` : admin.key ? 'Admin kaliti kiritilgan' : 'Ism (audit uchun)'}
          </Button>
        </div>
      </div>

      {keyOpen && (
        <form
          className="grid gap-2 rounded-lg bg-slate-50 p-3 sm:grid-cols-[1fr_1fr_auto]"
          onSubmit={(e) => {
            e.preventDefault()
            saveAdmin(admin.key, admin.name)
            setKeyOpen(false)
          }}
        >
          <input
            className={INPUT}
            type="password"
            placeholder="Admin kaliti (server so'rasa)"
            value={admin.key}
            onChange={(e) => setAdmin({ ...admin, key: e.target.value })}
            autoComplete="off"
          />
          <input
            className={INPUT}
            placeholder="Ism (audit uchun)"
            value={admin.name}
            onChange={(e) => setAdmin({ ...admin, name: e.target.value })}
          />
          <Button type="submit" variant="ikkinchi">
            Saqlash
          </Button>
        </form>
      )}

      <form className="grid gap-2 sm:grid-cols-[11rem_minmax(0,1fr)] lg:grid-cols-[8.5rem_minmax(0,1.3fr)_minmax(0,1fr)_9rem_12.5rem_auto]" onSubmit={add}>
        <select className={INPUT} value={platform} onChange={(e) => setPlatform(e.target.value as Pf)} aria-label="Platforma">
          <option value="telegram">Telegram</option>
          <option value="instagram">Instagram</option>
        </select>
        <input
          className={INPUT}
          placeholder={platform === 'telegram' ? '@kanal yoki https://t.me/kanal' : '@akkaunt yoki instagram.com/akkaunt'}
          value={username}
          onChange={(e) => setUsername(e.target.value)}
        />
        {/* sm-lg: 2-qatorda til | izoh; lg dan boshlab bitta qatorda */}
        <input
          className={`${INPUT} sm:order-4 lg:order-none`}
          placeholder="Izoh (ixtiyoriy)"
          value={note}
          onChange={(e) => setNote(e.target.value)}
        />
        <select
          className={`${INPUT} sm:order-5 lg:order-none`}
          value={sourceKind}
          onChange={(e) => setSourceKind(e.target.value as SourceKind)}
          aria-label="Manba turi"
          title="Brend: o'z mahsuloti reklamasi; bloger va ommaviy kanal: boshqa brendlar reklamasi (yashirin reklama tekshiriladi)"
        >
          {kindOptions}
        </select>
        <select
          className={`${INPUT} sm:order-3 lg:order-none`}
          value={lang}
          onChange={(e) => setLang(e.target.value as SourceLanguage)}
          aria-label="Videolardagi nutq tili"
          title="Videolardagi nutq tili: aralash bo'lsa har videoda aniqlanadi"
        >
          {langOptions}
        </select>
        <Button type="submit" className="sm:order-6 lg:order-none" loading={busy === 'qosh'} disabled={!username.trim()}>
          + Manba qo'shish
        </Button>
      </form>

      {result && (
        <div className="rounded-lg bg-yashil-bg px-3 py-2 text-sm text-yashil">
          {result.text}
          {result.warn && <div className="mt-1 text-amber-700">{result.warn}</div>}
        </div>
      )}
      {error && <div className="rounded-lg bg-qizil-bg px-3 py-2 text-sm text-qizil">{error}</div>}

      {bulkIds && <BulkCheckDialog ids={bulkIds} onClose={() => setBulkIds(null)} />}

      {order.length > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-3">
          <span className="text-sm text-slate-500">
            Manbalarni belgilab, oxirgi postlarini birdan tekshiring: topilmalar bildirishnoma navbatiga tushadi.
          </span>
          <Button
            variant="ikkinchi"
            disabled={selected.size === 0}
            onClick={() => setBulkIds(order.filter((m) => selected.has(m.id)).map((m) => m.id))}
          >
            Tanlanganlarni tekshirish ({selected.size})
          </Button>
        </div>
      )}

      {order.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs tracking-wide text-slate-500 uppercase">
              <tr className="border-b border-slate-200">
                <th className="w-8 py-2 pr-2">
                  <input
                    type="checkbox"
                    aria-label="Hammasini tanlash"
                    checked={selected.size > 0 && selected.size === order.length}
                    onChange={(e) => setSelected(e.target.checked ? new Set(order.map((m) => m.id)) : new Set())}
                    className="size-4 accent-brand"
                  />
                </th>
                <th className="py-2 pr-3 font-semibold">Manba</th>
                <th className="hidden py-2 pr-3 font-semibold md:table-cell">Holat</th>
                <th className="hidden py-2 pr-3 font-semibold md:table-cell">Turi</th>
                <th className="hidden py-2 pr-3 font-semibold md:table-cell">Nutq tili</th>
                <th className="hidden py-2 pr-3 font-semibold md:table-cell">Oxirgi tekshiruv</th>
                <th className="hidden py-2 pr-3 font-semibold lg:table-cell">Oxirgi xato</th>
                <th className="hidden py-2 pr-3 text-right font-semibold md:table-cell">Bildirishnoma</th>
                <th className="py-2 font-semibold" />
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {order.map((m) => (
                <tr key={m.id} className={m.faol ? '' : 'text-slate-400'}>
                  <td className="py-2 pr-2 align-top md:align-middle">
                    <input
                      type="checkbox"
                      aria-label={`${m.nomi}: tanlash`}
                      checked={selected.has(m.id)}
                      onChange={(e) => {
                        const next = new Set(selected)
                        if (e.target.checked) next.add(m.id)
                        else next.delete(m.id)
                        setSelected(next)
                      }}
                      className="size-4 accent-brand"
                    />
                  </td>
                  <td className="py-2 pr-3">
                    <div className="flex items-start gap-2">
                      <PlatformIcon platform={m.platforma} className="mt-0.5 size-4 shrink-0" />
                      <div className="min-w-0">
                        <Link to={`/manba/${m.id}`} className="font-medium break-words text-slate-900 hover:text-brand hover:underline">
                          {m.nomi}
                        </Link>
                        <div className="text-xs break-words text-slate-500">
                          {PLATFORM[m.platforma]} · @{m.username}
                          {m.izoh && ` · ${m.izoh}`}
                          {m.qoshgan && ` · qo'shgan: ${m.qoshgan}`}
                        </div>
                        {/* telefonda: holat, til, tekshiruv va xato shu yerda (ustunlar yashirin) */}
                        <div className="mt-1.5 flex flex-wrap items-center gap-2 text-xs md:hidden">
                          <span className={`rounded-full px-2 py-0.5 font-semibold ${m.faol ? 'bg-yashil-bg text-yashil' : 'bg-slate-100 text-slate-500'}`}>
                            {m.faol ? 'Kuzatilmoqda' : 'Faol emas'}
                          </span>
                          <select
                            className="rounded border border-slate-200 bg-white px-1.5 py-0.5 text-xs disabled:opacity-50"
                            value={m.turi ?? 'bloger'}
                            disabled={busy === m.id}
                            onChange={(e) => changeSourceKind(m, e.target.value as SourceKind)}
                            aria-label={`${m.nomi}: manba turi`}
                          >
                            {kindOptions}
                          </select>
                          <select
                            className="rounded border border-slate-200 bg-white px-1.5 py-0.5 text-xs disabled:opacity-50"
                            value={m.til ?? 'aralash'}
                            disabled={busy === m.id}
                            onChange={(e) => applyLang(m, e.target.value as SourceLanguage)}
                            aria-label={`${m.nomi}: nutq tili`}
                          >
                            {langOptions}
                          </select>
                          <span className="text-slate-500">
                            {m.oxirgi_tekshiruv ? relativeTime(m.oxirgi_tekshiruv) : 'hali tekshirilmagan'} · {m.bildirishnomalar ?? 0} bildirishnoma
                          </span>
                        </div>
                        {m.oxirgi_xato && <div className="mt-1 text-xs break-words text-qizil lg:hidden">{m.oxirgi_xato}</div>}
                      </div>
                    </div>
                  </td>
                  <td className="hidden py-2 pr-3 md:table-cell">
                    <span
                      className={`rounded-full px-2 py-0.5 text-xs font-semibold ${m.faol ? 'bg-yashil-bg text-yashil' : 'bg-slate-100 text-slate-500'}`}
                    >
                      {m.faol ? 'Kuzatilmoqda' : 'Faol emas'}
                    </span>
                  </td>
                  <td className="hidden py-2 pr-3 md:table-cell">
                    <select
                      className="rounded border border-slate-200 bg-white px-1.5 py-0.5 text-xs disabled:opacity-50"
                      value={m.turi ?? 'bloger'}
                      disabled={busy === m.id}
                      onChange={(e) => changeSourceKind(m, e.target.value as SourceKind)}
                      aria-label={`${m.nomi}: manba turi`}
                    >
                      {kindOptions}
                    </select>
                  </td>
                  <td className="hidden py-2 pr-3 md:table-cell">
                    <select
                      className="rounded border border-slate-200 bg-white px-1.5 py-0.5 text-xs disabled:opacity-50"
                      value={m.til ?? 'aralash'}
                      disabled={busy === m.id}
                      onChange={(e) => applyLang(m, e.target.value as SourceLanguage)}
                      aria-label={`${m.nomi}: nutq tili`}
                    >
                      {langOptions}
                    </select>
                  </td>
                  <td className="hidden py-2 pr-3 whitespace-nowrap text-slate-600 md:table-cell">
                    {m.oxirgi_tekshiruv ? relativeTime(m.oxirgi_tekshiruv) : <span className="text-slate-400">—</span>}
                  </td>
                  <td className="hidden max-w-xs truncate py-2 pr-3 text-xs text-qizil lg:table-cell" title={m.oxirgi_xato ?? undefined}>
                    {m.oxirgi_xato ?? <span className="text-slate-400">—</span>}
                  </td>
                  <td className="hidden py-2 pr-3 text-right tabular-nums md:table-cell">{m.bildirishnomalar ?? 0}</td>
                  <td className="py-2 text-right align-top whitespace-nowrap md:align-middle">
                    <Button variant="oddiy" className="px-2.5! py-1!" onClick={() => setBulkIds([m.id])}>
                      Tekshirish
                    </Button>
                    <Button
                      variant={m.faol ? 'oddiy' : 'ikkinchi'}
                      className="px-2.5! py-1!"
                      loading={busy === m.id}
                      onClick={() => activate(m, !m.faol)}
                    >
                      {m.faol ? "To'xtatish" : 'Yoqish'}
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  )
}
