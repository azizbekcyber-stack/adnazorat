// Kuzatiladigan manbalarni boshqarish: qo'shish, yoqish/o'chirish, izoh, til. Serverda ADMIN_TOKEN bo'lmasa (demo)
// kalitsiz; bo'lsa, kalit maydoni server 401 qaytarganda ochiladi. Har amal serverda audit logga yoziladi. Manba butunlay o'chirilmaydi: faolsizlantiriladi, tarixi qoladi.
import { useState, type FormEvent } from 'react'
import { nisbiyVaqt, qisqaSon } from '../lib/format'
import {
  adminOl,
  adminSaqla,
  MANBA_TILI,
  manbaQosh,
  manbaYangila,
  PLATFORMA,
  type KuzatuvManbasi,
  type ManbaTili,
} from '../lib/kuzatuv'
import { PlatformaIkonka } from './Platforma'
import { Card, INPUT, Tugma } from './ui'

type Pl = 'telegram' | 'instagram'

export function ManbalarBoshqaruvi({ manbalar, namuna }: { manbalar: KuzatuvManbasi[]; namuna: boolean }) {
  const [admin, setAdmin] = useState(adminOl())
  const [kalitOchiq, setKalitOchiq] = useState(false) // server kalit so'rasagina (401) ochiladi
  const [platforma, setPlatforma] = useState<Pl>('telegram')
  const [username, setUsername] = useState('')
  const [izoh, setIzoh] = useState('')
  const [til, setTil] = useState<ManbaTili>('aralash')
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
      const r = await manbaQosh({ platforma, username: username.trim(), izoh: izoh.trim() || undefined, til })
      const m = r.manba
      const tasdiq =
        m.platforma === 'instagram'
          ? `${m.nomi} (@${m.username})${m.auditoriya != null ? ` · ${qisqaSon(m.auditoriya)} obunachi` : ''}`
          : `${m.nomi} (@${m.username})${m.auditoriya != null ? ` · ${qisqaSon(m.auditoriya)} obunachi` : ''}`
      setNatija({ matn: `Qo'shildi: ${tasdiq}`, ogoh: r.ogohlantirish })
      setUsername('')
      setIzoh('')
      setTil('aralash')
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
        <Tugma tur="oddiy" onClick={() => setKalitOchiq((x) => !x)}>
          {admin.ism ? `Inspektor: ${admin.ism}` : admin.kalit ? 'Admin kaliti kiritilgan' : 'Ism (audit uchun)'}
        </Tugma>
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

      <form className="grid gap-2 sm:grid-cols-[9rem_1fr_1fr_11rem_auto]" onSubmit={qosh}>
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
        <input className={INPUT} placeholder="Izoh (ixtiyoriy)" value={izoh} onChange={(e) => setIzoh(e.target.value)} />
        <select
          className={INPUT}
          value={til}
          onChange={(e) => setTil(e.target.value as ManbaTili)}
          aria-label="Videolardagi nutq tili"
          title="Videolardagi nutq tili: aralash bo'lsa har videoda aniqlanadi"
        >
          {tilTanlovi}
        </select>
        <Tugma type="submit" yuklanmoqda={band === 'qosh'} disabled={!username.trim()}>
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
                <th className="py-2 pr-3 font-semibold">Holat</th>
                <th className="py-2 pr-3 font-semibold">Nutq tili</th>
                <th className="py-2 pr-3 font-semibold">Oxirgi tekshiruv</th>
                <th className="py-2 pr-3 font-semibold">Oxirgi xato</th>
                <th className="py-2 pr-3 text-right font-semibold">Bildirishnoma</th>
                <th className="py-2 font-semibold" />
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {tartib.map((m) => (
                <tr key={m.id} className={m.faol ? '' : 'text-slate-400'}>
                  <td className="py-2 pr-3">
                    <div className="flex items-center gap-2">
                      <PlatformaIkonka platforma={m.platforma} className="size-4 shrink-0" />
                      <div className="min-w-0">
                        <div className="truncate font-medium text-slate-900">{m.nomi}</div>
                        <div className="truncate text-xs text-slate-500">
                          {PLATFORMA[m.platforma]} · @{m.username}
                          {m.izoh && ` · ${m.izoh}`}
                          {m.qoshgan && ` · qo'shgan: ${m.qoshgan}`}
                        </div>
                      </div>
                    </div>
                  </td>
                  <td className="py-2 pr-3">
                    <span
                      className={`rounded-full px-2 py-0.5 text-xs font-semibold ${m.faol ? 'bg-yashil-bg text-yashil' : 'bg-slate-100 text-slate-500'}`}
                    >
                      {m.faol ? 'Kuzatilmoqda' : 'Faol emas'}
                    </span>
                  </td>
                  <td className="py-2 pr-3">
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
                  <td className="py-2 pr-3 whitespace-nowrap text-slate-600">
                    {m.oxirgi_tekshiruv ? nisbiyVaqt(m.oxirgi_tekshiruv) : '—'}
                  </td>
                  <td className="max-w-xs truncate py-2 pr-3 text-xs text-qizil" title={m.oxirgi_xato ?? undefined}>
                    {m.oxirgi_xato ?? <span className="text-slate-400">—</span>}
                  </td>
                  <td className="py-2 pr-3 text-right tabular-nums">{m.bildirishnomalar ?? 0}</td>
                  <td className="py-2 text-right">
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
