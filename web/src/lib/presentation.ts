// Taqdimot rejimi: serverdagi .env TAQDIMOT=1 bo'lsagina (UI'da tugma yo'q, standart o'chiq). Yoqilganda manba
// ismi, @username va avatar yashiriladi (xiralashtiriladi). Server /api/health da "taqdimot" ni beradi.
import { useEffect, useState } from 'react'
import { request } from './api'

let cached: Promise<boolean> | null = null

function load(): Promise<boolean> {
  cached ??= request<{ taqdimot?: boolean }>('/api/health').then(
    (h) => !!h.taqdimot,
    () => false,
  )
  return cached
}

export function usePresentation(): boolean {
  const [on, setOn] = useState(false)
  useEffect(() => {
    let alive = true
    load().then((v) => alive && setOn(v))
    return () => {
      alive = false
    }
  }, [])
  return on
}
