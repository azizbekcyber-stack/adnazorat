// Daraja ranglari (Tailwind klasslari). Ranglar index.css @theme da.
import type { Severity } from './types'

export const SEVERITY_CLASS: Record<Severity, { text: string; bg: string; border: string; mark: string }> = {
  QIZIL: { text: 'text-qizil', bg: 'bg-qizil-bg', border: 'border-qizil', mark: 'bg-qizil-mark decoration-qizil' },
  SARIQ: { text: 'text-sariq', bg: 'bg-sariq-bg', border: 'border-sariq', mark: 'bg-sariq-mark decoration-sariq' },
  YASHIL: { text: 'text-yashil', bg: 'bg-yashil-bg', border: 'border-yashil', mark: 'bg-yashil-mark decoration-yashil' },
}

