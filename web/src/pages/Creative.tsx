// Kreativ (KREATIV=1): bitta reklama qayerlarda ko'ringan — joylashuvlar, belgi, holat, qamrov, moslik sababi.
import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router'
import { Card, ErrorBlock, Loading, PageHeader, SectionTitle, Stat } from '../components/ui'
import { localTime, shortNumber } from '../lib/format'
import { getCreative, type Creative } from '../lib/network'

const STATE: Record<string, string> = {
  yangi: "ko'rilmagan",
  korilmoqda: "ko'rilmoqda",
  tasdiqlangan: 'tasdiqlangan',
  rad_etilgan: 'asossiz',
  bekor_qilindi: 'bekor qilindi',
  reklama: 'reklama (bildirishnomasiz)',
  noaniq: 'noaniq',
  yashirin_reklama_ehtimoli: 'yashirin reklama ehtimoli',
}

export function CreativePage() {
  const { id = '' } = useParams()
  const [c, setC] = useState<Creative | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let alive = true
    getCreative(id)
      .then((x) => alive && setC(x))
      .catch((e) => alive && setError(e instanceof Error ? e.message : String(e)))
    return () => {
      alive = false
    }
  }, [id])

  if (error) return <ErrorBlock>{error}</ErrorBlock>
  if (!c) return <Loading />
  return (
    <div className="space-y-6">
      <PageHeader title={`Kreativ ${c.id}`} description={c.reklama_beruvchi ? `Reklama beruvchi: ${c.reklama_beruvchi}` : undefined} />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Joylashuvlar" value={c.soni} note={`${c.manbalar} ta manba`} />
        <Stat label="Birinchi ko'rilgan" value={c.birinchi ? localTime(c.birinchi) : '—'} />
        <Stat label="Oxirgi ko'rilgan" value={c.oxirgi ? localTime(c.oxirgi) : '—'} />
        <Stat label="Jami qamrov" value={c.jami_qamrov ? shortNumber(c.jami_qamrov) : '—'} />
      </div>
      <Card className="p-0! sm:p-0!">
        <div className="px-5 pt-5 sm:px-6">
          <SectionTitle>Joylashuvlar</SectionTitle>
        </div>
        <div className="mt-2 overflow-x-auto">
          <table className="w-full min-w-[720px] text-sm">
            <thead className="bg-slate-50 text-xs text-slate-500 uppercase">
              <tr>
                <th className="px-5 py-2 text-left font-semibold">Manba</th>
                <th className="px-2 py-2 text-left font-semibold">Sana</th>
                <th className="px-2 py-2 text-right font-semibold">Qamrov</th>
                <th className="px-2 py-2 text-left font-semibold">Belgi</th>
                <th className="px-2 py-2 text-left font-semibold">Holat</th>
                <th className="px-5 py-2 text-left font-semibold">Moslik</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {c.joylashuvlar.map((p) => (
                <tr key={p.hisobot}>
                  <td className="px-5 py-2">
                    <div className="font-medium">@{p.kanal}</div>
                    <div className="flex gap-2 text-xs">
                      {p.bildirishnoma ? (
                        <Link to={`/kuzatuv/${p.bildirishnoma}`} className="text-brand hover:underline">
                          bildirishnoma
                        </Link>
                      ) : (
                        <Link to={`/natija/${p.hisobot}`} className="text-brand hover:underline">
                          natija
                        </Link>
                      )}
                      {p.havola?.startsWith('http') && (
                        <a href={p.havola} target="_blank" rel="noreferrer" className="text-slate-400 hover:underline">
                          asl post
                        </a>
                      )}
                      {p.qayta_ishlatilgan && <span className="text-purple-700">tahlil qayta ishlatildi</span>}
                    </div>
                  </td>
                  <td className="px-2 py-2 text-slate-600">{p.sana ? localTime(p.sana) : '—'}</td>
                  <td className="px-2 py-2 text-right tabular-nums">{p.qamrov ? shortNumber(p.qamrov) : '—'}</td>
                  <td className="px-2 py-2">
                    {p.belgi_bor === true ? (
                      <span className="text-yashil">bor</span>
                    ) : p.belgi_bor === false ? (
                      <span className="font-semibold text-qizil">yo'q</span>
                    ) : (
                      <span className="text-slate-400">noma'lum</span>
                    )}
                  </td>
                  <td className="px-2 py-2 text-slate-600">{p.holat ? (STATE[p.holat] ?? p.holat) : '—'}</td>
                  <td className="px-5 py-2 text-xs text-slate-500">{p.moslik ? `${p.moslik.sabab} (ball ${p.moslik.ball})` : 'asl'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  )
}
