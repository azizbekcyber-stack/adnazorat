// Fayl tanlash: sudrab tashlash, bosib tanlash yoki (rasm uchun) Ctrl+V bilan qo'yish.
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { bytes } from '../lib/format'

interface Props {
  accept: string
  file: File | null
  setFile: (f: File | null) => void
  check: (f: File) => string | null // xato matni yoki null
  icon: ReactNode
  text: string
  note: string
  view?: (url: string) => ReactNode
  pasteHint?: boolean // Ctrl+V bilan rasm qo'yish
}

export function FilePicker({ accept, file, setFile, check, icon, text, note, view, pasteHint }: Props) {
  const input = useRef<HTMLInputElement>(null)
  const [over, setOver] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const url = useMemo(() => (file ? URL.createObjectURL(file) : null), [file])
  useEffect(() => () => void (url && URL.revokeObjectURL(url)), [url])

  function takeFile(f: File | undefined | null) {
    if (!f) return
    const x = check(f)
    setError(x)
    if (!x) setFile(f)
  }

  useEffect(() => {
    if (!pasteHint) return
    const onPaste = (e: ClipboardEvent) => {
      const f = [...(e.clipboardData?.files ?? [])].find((x) => x.type.startsWith('image/'))
      if (f) {
        e.preventDefault()
        takeFile(f)
      }
    }
    window.addEventListener('paste', onPaste)
    return () => window.removeEventListener('paste', onPaste)
  })

  if (file && url)
    return (
      <div className="space-y-3">
        <div className="overflow-hidden rounded-xl border border-slate-200 bg-slate-100">{view?.(url)}</div>
        <div className="flex items-center justify-between gap-3 text-sm">
          <span className="min-w-0 truncate text-slate-600">
            {file.name} · {bytes(file.size)}
          </span>
          <button
            type="button"
            onClick={() => {
              setFile(null)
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
        onDragOver={(e) => (e.preventDefault(), setOver(true))}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          e.preventDefault()
          setOver(false)
          takeFile(e.dataTransfer.files[0])
        }}
        className={`flex w-full flex-col items-center gap-2 rounded-xl border-2 border-dashed px-6 py-12 text-center transition ${
          over ? 'border-brand bg-brand-bg' : 'border-slate-300 hover:border-slate-400 hover:bg-slate-50'
        }`}
      >
        <span className="text-slate-400">{icon}</span>
        <span className="font-semibold text-slate-800">{text}</span>
        <span className="text-sm text-slate-500">{note}</span>
      </button>
      <input ref={input} type="file" accept={accept} className="hidden" onChange={(e) => takeFile(e.target.files?.[0])} />
      {error && <p className="mt-2 text-sm text-qizil">{error}</p>}
    </div>
  )
}
