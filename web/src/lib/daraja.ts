// Daraja ranglari (Tailwind klasslari). Ranglar index.css @theme da.
import type { Daraja } from './types'

export const DARAJA_KLASS: Record<Daraja, { matn: string; fon: string; chegara: string; mark: string }> = {
  QIZIL: { matn: 'text-qizil', fon: 'bg-qizil-bg', chegara: 'border-qizil', mark: 'bg-qizil-mark decoration-qizil' },
  SARIQ: { matn: 'text-sariq', fon: 'bg-sariq-bg', chegara: 'border-sariq', mark: 'bg-sariq-mark decoration-sariq' },
  YASHIL: { matn: 'text-yashil', fon: 'bg-yashil-bg', chegara: 'border-yashil', mark: 'bg-yashil-mark decoration-yashil' },
}

