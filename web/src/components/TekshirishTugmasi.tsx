// "Manbalarni tekshirish" tugmasi: har faol manbadan eng so'nggi 1 ta post (oldin tekshirilgani qayta tekshirilmaydi).
// Tekshiruv fonda ketadi; tugma jarayonni ko'rsatadi (3/10 · instagram/akkaunt) va tugaganda natijani aytadi.
import { useEffect, useRef, useState } from 'react'
import { kuzatuvHolatiOl, tekshiruvniBoshla, type KuzatuvHolati } from '../lib/kuzatuv'
import { Tugma } from './ui'

export function TekshirishTugmasi({ className = '' }: { className?: string }) {
  const [holat, setHolat] = useState<KuzatuvHolati | null>(null)
  const [xato, setXato] = useState<string | null>(null)
  const [bosildi, setBosildi] = useState(false) // shu sahifada bosilgan tekshiruv: tugaganda natijani ko'rsatamiz
  const [natija, setNatija] = useState<string | null>(null)
  const oldingi = useRef(false)

  const ketmoqda = !!holat?.tekshirilmoqda

  useEffect(() => {
    let bekor = false
    const yukla = () =>
      kuzatuvHolatiOl()
        .then((h) => !bekor && setHolat(h))
        .catch(() => {})
    yukla()
    const t = setInterval(yukla, ketmoqda ? 3000 : 30_000) // ketayotganda tez-tez
    return () => {
      bekor = true
      clearInterval(t)
    }
  }, [ketmoqda])

  // ketayotgandan tugaganga o'tdi: shu sahifadan boshlangan bo'lsa natijani ko'rsatamiz
  useEffect(() => {
    if (oldingi.current && !ketmoqda && bosildi && holat?.oxirgi_natija) {
      const n = holat.oxirgi_natija
      setNatija(
        n.yangi_postlar === 0
          ? "Yangi post yo'q: so'nggi postlar oldin tekshirilgan"
          : `${n.yangi_postlar} ta yangi post, ${n.tahlil} tasi tahlil qilindi, ${n.bildirishnoma} ta bildirishnoma`,
      )
      setBosildi(false)
    }
    oldingi.current = ketmoqda
  }, [ketmoqda, bosildi, holat])

  async function bos() {
    setXato(null)
    setNatija(null)
    try {
      await tekshiruvniBoshla(1)
      setBosildi(true)
      setHolat((h) => (h ? { ...h, tekshirilmoqda: true } : h))
      oldingi.current = true
    } catch (e) {
      setXato(e instanceof Error ? e.message : String(e))
    }
  }

  const j = holat?.jarayon
  return (
    <div className={`flex flex-col items-end gap-1 ${className}`}>
      <Tugma onClick={bos} yuklanmoqda={ketmoqda} disabled={holat === null} title="Har faol manbadan eng so'nggi 1 ta post. Oldin tekshirilgan post qayta tekshirilmaydi.">
        {ketmoqda ? `Tekshirilmoqda${j && j.jami ? ` ${j.tayyor}/${j.jami}` : ''}` : 'Manbalarni tekshirish'}
      </Tugma>
      {ketmoqda && j?.joriy && <span className="max-w-64 truncate text-xs text-slate-500">{j.joriy}</span>}
      {!ketmoqda && natija && <span className="text-xs text-yashil">{natija}</span>}
      {xato && <span className="text-xs text-qizil">{xato}</span>}
    </div>
  )
}
