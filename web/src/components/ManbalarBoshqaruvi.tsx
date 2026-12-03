// Kuzatiladigan manbalarni boshqarish: qo'shish, yoqish/o'chirish, izoh, til. Serverda ADMIN_TOKEN bo'lmasa (demo)
// kalitsiz; bo'lsa, kalit maydoni server 401 qaytarganda ochiladi. Har amal serverda audit logga yoziladi. Manba butunlay o'chirilmaydi: faolsizlantiriladi, tarixi qoladi.
import { useState, type FormEvent } from 'react'
import { nisbiyVaqt, qisqaSon } from '../lib/format'
import {
  adminOl,
  adminSaqla,
  MANBA_TILI,
  MANBA_TURI,
  manbaQosh,
  manbaYangila,
  PLATFORMA,
  type KuzatuvManbasi,
  type ManbaTili,
  type ManbaTuri,
} from '../lib/kuzatuv'
import { PlatformaIkonka } from './Platforma'
import { TekshirishTugmasi } from './TekshirishTugmasi'
import { Card, INPUT, Tugma } from './ui'

type Pl = 'telegram' | 'instagram'

export function ManbalarBoshqaruvi({ manbalar, namuna }: { manbalar: KuzatuvManbasi[]; namuna: boolean }) {
  const [admin, setAdmin] = useState(adminOl())
  const [kalitOchiq, setKalitOchiq] = useState(false) // server kalit so'rasagina (401) ochiladi
  const [platforma, setPlatforma] = useState<Pl>('telegram')
  const [username, setUsername] = useState('')
  const [izoh, setIzoh] = useState('')
  const [til, setTil] = useState<ManbaTili>('aralash')
  const [turi, setTuri] = useState<ManbaTuri>('bloger')
  const [band, setBand] = useState<string | null>(null)
  const [xato, setXato] = useState<string | null>(null)
  const [natija, setNatija] = useState<{ matn: string; ogoh?: string | null } | null>(null)

  if (namuna) {
    return (
      <p className="text-sm text-slate-500">
        Manbalarni qo'shish va o'chirish server ulanganda ishlaydi (hozir namuna ma'lumot ko'rsatilmoqda).
      </p>
    )
  }

  const royxat = manbalar.filter((m) => m.username) // server registridagilar

  function xatoKorsat(err: unknown) {
    const matn = err instanceof Error ? err.message : String(err)
    setXato(matn)
    if (matn.includes('Admin kaliti')) setKalitOchiq(true) // serverda ADMIN_TOKEN bor: kalit kiritilsin
  }
  const tartib = [...royxat].sort((a, b) => Number(b.faol) - Number(a.faol) || a.nomi.localeCompare(b.nomi))

  async function qosh(e: FormEvent) {
    e.preventDefault()
    if (!username.trim()) return
    setBand('qosh')
    setXato(null)
    setNatija(null)
    try {
      const r = await manbaQosh({ platforma, username: username.trim(), izoh: izoh.trim() || undefined, til, turi })
      const m = r.manba
      const tasdiq =
        m.platforma === 'instagram'
          ? `${m.nomi} (@${m.username})${m.auditoriya != null ? ` · ${qisqaSon(m.auditoriya)} obunachi` : ''}`
          : `${m.nomi} (@${m.username})${m.auditoriya != null ? ` · ${qisqaSon(m.auditoriya)} obunachi` : ''}`
      setNatija({ matn: `Qo'shildi: ${tasdiq}`, ogoh: r.ogohlantirish })
      setUsername('')
      setIzoh('')
      setTil('aralash')
      setTuri('bloger')
    } catch (err) {
      xatoKorsat(err)
    } finally {
      setBand(null)
    }
  }

  async function faolQil(m: KuzatuvManbasi, faol: boolean) {
    const savol = faol
      ? `${m.nomi} (@${m.username}) yana kuzatilsinmi?`
      : `${m.nomi} (@${m.username}) kuzatuvdan chiqarilsinmi?\nManba o'chirilmaydi: eski bildirishnomalar va dalillar saqlanib qoladi.`
    if (!window.confirm(savol)) return
    setBand(m.id)
    setXato(null)
    try {
      await manbaYangila(m.id, { faol })
    } catch (err) {
      xatoKorsat(err)
    } finally {
      setBand(null)
    }
  }

  async function turQoy(m: KuzatuvManbasi, yangi: ManbaTuri) {
    setBand(m.id)
    setXato(null)
    try {
      await manbaYangila(m.id, { turi: yangi })
    } catch (err) {
      xatoKorsat(err)
    } finally {
      setBand(null)
    }
  }

  const turTanlovi = Object.entries(MANBA_TURI).map(([k, v]) => (
    <option key={k} value={k}>
      {v}
    </option>
  ))

  async function tilQoy(m: KuzatuvManbasi, yangi: ManbaTili) {
    setBand(m.id)
    setXato(null)
    try {
      await manbaYangila(m.id, { til: yangi })
    } catch (err) {
      xatoKorsat(err)
    } finally {
      setBand(null)
    }
  }

  const tilTanlovi = Object.entries(MANBA_TILI).map(([k, v]) => (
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
          <TekshirishTugmasi />
          <Tugma tur="oddiy" onClick={() => setKalitOchiq((x) => !x)}>
            {admin.ism ? `Inspektor: ${admin.ism}` : admin.kalit ? 'Admin kaliti kiritilgan' : 'Ism (audit uchun)'}
          </Tugma>
        </div>
      </div>

      {kalitOchiq && (
        <form
          className="grid gap-2 rounded-lg bg-slate-50 p-3 sm:grid-cols-[1fr_1fr_auto]"
          onSubmit={(e) => {
            e.preventDefault()
            adminSaqla(admin.kalit, admin.ism)
            setKalitOchiq(false)
          }}
        >
          <input
            className={INPUT}
            type="password"
            placeholder="Admin kaliti (server so'rasa)"
            value={admin.kalit}
            onChange={(e) => setAdmin({ ...admin, kalit: e.target.value })}
            autoComplete="off"
          />
          <input
            className={INPUT}
            placeholder="Ism (audit uchun)"
            value={admin.ism}
            onChange={(e) => setAdmin({ ...admin, ism: e.target.value })}
          />
          <Tugma type="submit" tur="ikkinchi">
            Saqlash
          </Tugma>
        </form>
      )}

      <form className="grid gap-2 sm:grid-cols-[11rem_minmax(0,1fr)] lg:grid-cols-[8.5rem_minmax(0,1.3fr)_minmax(0,1fr)_9rem_12.5rem_auto]" onSubmit={qosh}>
        <select className={INPUT} value={platforma} onChange={(e) => setPlatforma(e.target.value as Pl)} aria-label="Platforma">
          <option value="telegram">Telegram</option>
          <option value="instagram">Instagram</option>
        </select>
        <input
          className={INPUT}
          placeholder={platforma === 'telegram' ? '@kanal yoki https://t.me/kanal' : '@akkaunt yoki instagram.com/akkaunt'}
          value={username}
          onChange={(e) => setUsername(e.target.value)}
        />
        {/* sm-lg: 2-qatorda til | izoh; lg dan boshlab bitta qatorda */}
        <input
          className={`${INPUT} sm:order-4 lg:order-none`}
          placeholder="Izoh (ixtiyoriy)"
          value={izoh}
          onChange={(e) => setIzoh(e.target.value)}
        />
        <select
          className={`${INPUT} sm:order-5 lg:order-none`}
          value={turi}
          onChange={(e) => setTuri(e.target.value as ManbaTuri)}
          aria-label="Manba turi"
          title="Brend: o'z mahsuloti reklamasi; bloger va ommaviy kanal: boshqa brendlar reklamasi (yashirin reklama tekshiriladi)"
        >
          {turTanlovi}
        </select>
        <select
          className={`${INPUT} sm:order-3 lg:order-none`}
          value={til}
          onChange={(e) => setTil(e.target.value as ManbaTili)}
          aria-label="Videolardagi nutq tili"
          title="Videolardagi nutq tili: aralash bo'lsa har videoda aniqlanadi"
        >
          {tilTanlovi}
        </select>
        <Tugma type="submit" className="sm:order-6 lg:order-none" yuklanmoqda={band === 'qosh'} disabled={!username.trim()}>
          + Manba qo'shish
        </Tugma>
      </form>

      {natija && (
        <div className="rounded-lg bg-yashil-bg px-3 py-2 text-sm text-yashil">
          {natija.matn}
          {natija.ogoh && <div className="mt-1 text-amber-700">{natija.ogoh}</div>}
        </div>
      )}
      {xato && <div className="rounded-lg bg-qizil-bg px-3 py-2 text-sm text-qizil">{xato}</div>}

      {tartib.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs tracking-wide text-slate-500 uppercase">
              <tr className="border-b border-slate-200">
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
              {tartib.map((m) => (
                <tr key={m.id} className={m.faol ? '' : 'text-slate-400'}>
                  <td className="py-2 pr-3">
                    <div className="flex items-start gap-2">
                      <PlatformaIkonka platforma={m.platforma} className="mt-0.5 size-4 shrink-0" />
                      <div className="min-w-0">
                        <div className="font-medium break-words text-slate-900">{m.nomi}</div>
                        <div className="text-xs break-words text-slate-500">
                          {PLATFORMA[m.platforma]} · @{m.username}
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
                            disabled={band === m.id}
                            onChange={(e) => turQoy(m, e.target.value as ManbaTuri)}
                            aria-label={`${m.nomi}: manba turi`}
                          >
                            {turTanlovi}
                          </select>
                          <select
                            className="rounded border border-slate-200 bg-white px-1.5 py-0.5 text-xs disabled:opacity-50"
                            value={m.til ?? 'aralash'}
                            disabled={band === m.id}
                            onChange={(e) => tilQoy(m, e.target.value as ManbaTili)}
                            aria-label={`${m.nomi}: nutq tili`}
                          >
                            {tilTanlovi}
                          </select>
                          <span className="text-slate-500">
                            {m.oxirgi_tekshiruv ? nisbiyVaqt(m.oxirgi_tekshiruv) : 'hali tekshirilmagan'} · {m.bildirishnomalar ?? 0} bildirishnoma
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
                      disabled={band === m.id}
                      onChange={(e) => turQoy(m, e.target.value as ManbaTuri)}
                      aria-label={`${m.nomi}: manba turi`}
                    >
                      {turTanlovi}
                    </select>
                  </td>
                  <td className="hidden py-2 pr-3 md:table-cell">
                    <select
                      className="rounded border border-slate-200 bg-white px-1.5 py-0.5 text-xs disabled:opacity-50"
                      value={m.til ?? 'aralash'}
                      disabled={band === m.id}
                      onChange={(e) => tilQoy(m, e.target.value as ManbaTili)}
                      aria-label={`${m.nomi}: nutq tili`}
                    >
                      {tilTanlovi}
                    </select>
                  </td>
                  <td className="hidden py-2 pr-3 whitespace-nowrap text-slate-600 md:table-cell">
                    {m.oxirgi_tekshiruv ? nisbiyVaqt(m.oxirgi_tekshiruv) : <span className="text-slate-400">—</span>}
                  </td>
                  <td className="hidden max-w-xs truncate py-2 pr-3 text-xs text-qizil lg:table-cell" title={m.oxirgi_xato ?? undefined}>
                    {m.oxirgi_xato ?? <span className="text-slate-400">—</span>}
                  </td>
                  <td className="hidden py-2 pr-3 text-right tabular-nums md:table-cell">{m.bildirishnomalar ?? 0}</td>
                  <td className="py-2 text-right align-top md:align-middle">
                    <Tugma
                      tur={m.faol ? 'oddiy' : 'ikkinchi'}
                      className="px-2.5! py-1!"
                      yuklanmoqda={band === m.id}
                      onClick={() => faolQil(m, !m.faol)}
                    >
                      {m.faol ? "To'xtatish" : 'Yoqish'}
                    </Tugma>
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
