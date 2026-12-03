// Render xatosi oq ekran bermasin: "Sahifani ko'rsatishda xato", "Orqaga" tugmasi va xato kodi; xato konsolga ham
// yoziladi. Butun ilova va har bir sahifa (marshrut) o'z chegarasida: bitta sahifa yiqilsa, menyu ishlayveradi.
import { Component, type ErrorInfo, type ReactNode } from 'react'

/** Qisqa xato kodi (xabar va komponentdan): foydalanuvchi aytsa, konsoldagi yozuv bilan solishtiriladi. */
function errorCode(e: Error, where = ''): string {
  let h = 0
  for (const ch of `${e.name}:${e.message}:${where}`) h = (Math.imul(31, h) + ch.charCodeAt(0)) | 0
  return `UI-${(h >>> 0).toString(16).padStart(8, '0').slice(0, 6).toUpperCase()}`
}

interface State {
  error: Error | null
  code: string
}

export class ErrorBoundary extends Component<{ children: ReactNode; scope?: string }, State> {
  state: State = { error: null, code: '' }

  static getDerivedStateFromError(error: Error): Partial<State> {
    return { error }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    const where = (info.componentStack ?? '').trim().split('\n')[0] ?? ''
    const code = errorCode(error, where)
    this.setState({ code })
    console.error(`[${code}] Sahifani ko'rsatishda xato (${this.props.scope ?? 'ilova'}):`, error, info.componentStack)
  }

  render() {
    const { error, code } = this.state
    if (!error) return this.props.children
    return (
      <div role="alert" className="mx-auto max-w-xl space-y-3 rounded-2xl border border-qizil/40 bg-white p-6 shadow-sm">
        <h1 className="text-lg font-bold text-slate-900">Sahifani ko'rsatishda xato</h1>
        <p className="text-sm text-slate-600">
          Bu sahifa ochilmadi. Boshqa sahifalar ishlayveradi. Muammo takrorlansa, xato kodini jamoaga yuboring.
        </p>
        <p className="font-mono text-sm text-slate-800">
          Xato kodi: <b>{code || '…'}</b>
        </p>
        <p className="font-mono text-xs break-words text-slate-500">
          {error.name}: {error.message}
        </p>
        <div className="flex gap-2 pt-1">
          <button
            type="button"
            onClick={() => window.history.back()}
            className="rounded-lg bg-brand px-4 py-2 text-sm font-semibold text-white hover:bg-brand-hover"
          >
            ← Orqaga
          </button>
          <a href="#/" className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-semibold hover:bg-slate-50">
            Bosh sahifa
          </a>
        </div>
      </div>
    )
  }
}
