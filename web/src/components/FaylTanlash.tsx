// Fayl tanlash: sudrab tashlash, bosib tanlash yoki (rasm uchun) Ctrl+V bilan qo'yish.
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { bayt } from '../lib/format'

interface Props {
  accept: string
  fayl: File | null
  setFayl: (f: File | null) => void
  tekshir: (f: File) => string | null // xato matni yoki null
  ikonka: ReactNode
  matn: string
  izoh: string
  korinish?: (url: string) => ReactNode
  joylashtirish?: boolean // Ctrl+V bilan rasm qo'yish
}

export function FaylTanlash({ accept, fayl, setFayl, tekshir, ikonka, matn, izoh, korinish, joylashtirish }: Props) {
  const input = useRef<HTMLInputElement>(null)
  const [ustida, setUstida] = useState(false)
  const [xato, setXato] = useState<string | null>(null)
  const url = useMemo(() => (fayl ? URL.createObjectURL(fayl) : null), [fayl])
  useEffect(() => () => void (url && URL.revokeObjectURL(url)), [url])

  function qabul(f: File | undefined | null) {
    if (!f) return
    const x = tekshir(f)
    setXato(x)
    if (!x) setFayl(f)
  }

  useEffect(() => {
    if (!joylashtirish) return
    const onPaste = (e: ClipboardEvent) => {
      const f = [...(e.clipboardData?.files ?? [])].find((x) => x.type.startsWith('image/'))
      if (f) {
        e.preventDefault()
        qabul(f)
      }
    }
    window.addEventListener('paste', onPaste)
    return () => window.removeEventListener('paste', onPaste)
  })

  if (fayl && url)
    return (
      <div className="space-y-3">
        <div className="overflow-hidden rounded-xl border border-slate-200 bg-slate-100">{korinish?.(url)}</div>
        <div className="flex items-center justify-between gap-3 text-sm">
          <span className="min-w-0 truncate text-slate-600">
            {fayl.name} · {bayt(fayl.size)}
          </span>
          <button
            type="button"
            onClick={() => {
              setFayl(null)
              if (input.current) input.current.value = ''
            }}
            className="shrink-0 font-medium text-brand hover:underline"
          >
            Boshqa fayl
          </button>
        </div>
      </div>
    )

  return (
    <div>
      <button
        type="button"
        onClick={() => input.current?.click()}
        onDragOver={(e) => (e.preventDefault(), setUstida(true))}
        onDragLeave={() => setUstida(false)}
        onDrop={(e) => {
          e.preventDefault()
          setUstida(false)
          qabul(e.dataTransfer.files[0])
        }}
        className={`flex w-full flex-col items-center gap-2 rounded-xl border-2 border-dashed px-6 py-12 text-center transition ${
          ustida ? 'border-brand bg-brand-bg' : 'border-slate-300 hover:border-slate-400 hover:bg-slate-50'
        }`}
      >
        <span className="text-slate-400">{ikonka}</span>
        <span className="font-semibold text-slate-800">{matn}</span>
        <span className="text-sm text-slate-500">{izoh}</span>
      </button>
      <input ref={input} type="file" accept={accept} className="hidden" onChange={(e) => qabul(e.target.files?.[0])} />
      {xato && <p className="mt-2 text-sm text-qizil">{xato}</p>}
    </div>
  )
}
