// Manba bo'yicha ishlar: "qoidabuzarlik" faqat inspektor tasdiqlaganlari; ochiq SARIQ/QIZIL — "tekshiruv kutilmoqda".
// Raqamlar serverdan (app/stats.case_counts): Manbalar, Panel va Navbat bir xil sanaydi.
import { Link } from 'react-router'
import { openCases as open, openRed, type MonitoringSource } from '../lib/monitoring'

export function SourceCases({ m, className = '' }: { m: MonitoringSource; className?: string }) {
  const to = `/kuzatuv?manba=${m.id}&holat=hammasi`
  const noAlert = m.bildirishnomasiz ?? 0
  const likely = m.ehtimol ?? 0
  const likelyLine = likely > 0 && (
    <Link to={`/kuzatuv?manba=${m.id}&holat=ehtimol`} className="font-semibold text-purple-800 hover:underline">
      {likely} ta yashirin reklama ehtimoli →
    </Link>
  )
  if (open(m) === 0 && m.qoidabuzarlik === 0 && likely > 0) {
    return <span className={`flex flex-col gap-0.5 text-sm ${className}`}>{likelyLine}</span>
  }
  if (open(m) === 0 && m.qoidabuzarlik === 0) {
    return noAlert > 0 ? (
      <span className={`text-sm text-slate-500 ${className}`} title="Post «noaniq» (tijoriy dalil yo'q): tahlilda SARIQ/QIZIL, lekin bildirishnoma yaratilmaydi. Tarix'da ko'rinadi.">
        {noAlert} ta noaniq natija, bildirishnomasiz
      </span>
    ) : (
      <span className={`text-sm text-slate-400 ${className}`}>Shubha yo'q</span>
    )
  }
  return (
    <span className={`flex flex-col gap-0.5 text-sm ${className}`}>
      {open(m) > 0 && (
        <Link to={to} className={`font-semibold hover:underline ${openRed(m) > 0 ? 'text-orange-700' : 'text-sariq'}`}>
          {open(m)} ta tekshiruv kutilmoqda
          {openRed(m) > 0 && <span className="font-normal"> (QIZIL: {openRed(m)})</span>} →
        </Link>
      )}
      {likelyLine}
      {m.qoidabuzarlik > 0 && (
        <Link to={to} className="font-semibold text-qizil hover:underline">
          {m.qoidabuzarlik} ta tasdiqlangan qoidabuzarlik →
        </Link>
      )}
    </span>
  )
}
