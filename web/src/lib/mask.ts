// Ko'rsatishda uzun raqamlarni niqoblash (karta, telefon, hisob raqami): 10 va undan ko'p raqam -> 5616••••7926.
// Tahlil to'liq matn bilan ishlaydi (telefon raqami dalil); faqat UI va PDF da niqoblanadi (server: mask_numbers).
const LONG_NUMBER = /\+?\d(?:[\s\-()]*\d){9,}/g

export function maskNumbers(text: string | null | undefined): string {
  return (text ?? '').replace(LONG_NUMBER, (m) => {
    const digits = m.replace(/\D/g, '')
    return (m.startsWith('+') ? '+' : '') + digits.slice(0, 4) + '••••' + digits.slice(-4)
  })
}
