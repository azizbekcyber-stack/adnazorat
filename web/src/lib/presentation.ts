// Taqdimot rejimi: ekranni ko'rsatishda (hakamlar, ekran yozuvi) shaxsiy ma'lumot yashiriladi: manba ismi,
// @username va avatar (xiralashtiriladi). Sozlama brauzerda saqlanadi.
import { useEffect, useState } from 'react'

const KEY = 'ai17_taqdimot'
const EVENT = 'ai17-taqdimot'

export function isPresentation(): boolean {
  try {
    return localStorage.getItem(KEY) === '1'
  } catch {
    return false
  }
}

export function setPresentation(on: boolean) {
  try {
    localStorage.setItem(KEY, on ? '1' : '0')
  } catch {
    /* saqlanmasa ham shu sahifada ishlaydi */
  }
  window.dispatchEvent(new Event(EVENT))
}

export function usePresentation(): [boolean, (on: boolean) => void] {
  const [on, setOn] = useState(isPresentation)
  useEffect(() => {
    const sync = () => setOn(isPresentation())
    window.addEventListener(EVENT, sync)
    return () => window.removeEventListener(EVENT, sync)
  }, [])
  return [on, setPresentation]
}
