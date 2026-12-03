// Reklama kreativi (rasm yoki kadr). Faqat 16:9 kadr ramkani to'ldiradi; tik, kvadrat va keng rasmlar kesilmaydi: to'liq ko'rinadi,
// orqa fonda shu rasmning xira nusxasi. Rasm yo'q bo'lsa, matnning boshi ko'rsatiladi.
import { imageShape, type Material, type Platform } from '../lib/monitoring'
import { PlatformIcon } from './Platform'
import { maskNumbers } from '../lib/mask'

interface Props {
  material: Material
  platform: Platform
  text: string
  className?: string // balandlik yoki nisbat (aspect-*) shu yerdan
  large?: boolean
}

export function Creative({ material, platform, text, className = '', large = false }: Props) {
  if (!material.rasm)
    return (
      <div className={`relative flex flex-col justify-center overflow-hidden bg-slate-50 px-5 py-4 ${className}`}>
        <PlatformIcon platform={platform} className="absolute -right-4 -bottom-4 size-28 text-slate-200" />
        <p className={`relative font-serif leading-relaxed text-slate-700 ${large ? 'text-lg' : 'line-clamp-4 text-[15px]'}`}>
          «{maskNumbers(text)}»
        </p>
      </div>
    )

  if (imageShape(material) === 'yotiq')
    return (
      <div className={`overflow-hidden bg-slate-900 ${className}`}>
        <img src={material.rasm} alt="Reklama kreativi" loading="lazy" className="size-full object-cover" />
      </div>
    )

  return (
    <div className={`relative overflow-hidden bg-slate-900 ${className}`}>
      <img src={material.rasm} alt="" aria-hidden loading="lazy" className="absolute inset-0 size-full scale-125 object-cover opacity-50 blur-2xl" />
      <img src={material.rasm} alt="Reklama kreativi" loading="lazy" className="relative size-full object-contain" />
    </div>
  )
}
