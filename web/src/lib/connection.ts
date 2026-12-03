// Server bilan aloqa holati. Har so'rov 10 s timeout bilan; ketma-ket 3 ta muvaffaqiyatsiz so'rovdan keyingina
// "aloqa uzildi" (bitta sekin yoki uzilgan so'rov emas). Uzilganda sahifalar oxirgi haqiqiy ma'lumotni saqlaydi,
// tepada sariq banner chiqadi va har 5 s /api/health tekshiriladi; server qaytgach "server:qaytdi" hodisasi
// (sahifalar o'zini yangilaydi). Namuna (soxta) ma'lumot faqat dev bayrog'i VITE_MOCK=1 bilan.
import { useSyncExternalStore } from 'react'

/** Faqat `VITE_MOCK=1 npm run dev` (yoki build) bilan: namuna ma'lumot va har ekranda "NAMUNA MA'LUMOT" belgisi. */
export const MOCK = import.meta.env?.VITE_MOCK === '1' // ?.: node --test (Vite'siz) ham o'qiy oladi

export const TIMEOUT_MS = 10_000
export const FAILS_TO_OFFLINE = 3
const PING_MS = 5_000
const RECONNECT_EVENT = 'server:qaytdi'

/** Server javob bermadi (tarmoq xatosi, 10 s timeout yoki proksi 502/503/504). */
export class ServerUnavailable extends Error {
  constructor() {
    super("Server bilan aloqa yo'q")
    this.name = 'ServerUnavailable'
  }
}

type State = { fails: number; offline: boolean; lastOk: number | null }
let state: State = { fails: 0, offline: false, lastOk: null }
const listeners = new Set<() => void>()
let pinger: ReturnType<typeof setInterval> | null = null

function set(next: Partial<State>) {
  const was = state.offline
  state = { ...state, ...next }
  listeners.forEach((f) => f())
  if (was && !state.offline) {
    if (pinger) clearInterval(pinger)
    pinger = null
    window.dispatchEvent(new Event(RECONNECT_EVENT))
  }
  if (!was && state.offline && !pinger) pinger = setInterval(() => void ping(), PING_MS)
}

function ok() {
  set({ fails: 0, offline: false, lastOk: Date.now() })
}

function fail() {
  const fails = state.fails + 1
  set({ fails, offline: state.offline || fails >= FAILS_TO_OFFLINE })
}

async function ping() {
  try {
    await apiFetch('/api/health')
  } catch {
    /* hali yo'q: keyingi urinishda */
  }
}

/** fetch + 10 s timeout + aloqa holati. Tarmoq xatosi, timeout yoki 502/503/504 -> ServerUnavailable. */
export async function apiFetch(url: string, init?: RequestInit): Promise<Response> {
  const ctl = new AbortController()
  const timer = setTimeout(() => ctl.abort(), TIMEOUT_MS)
  if (init?.signal) init.signal.addEventListener('abort', () => ctl.abort())
  let res: Response
  try {
    res = await fetch(url, { ...init, signal: ctl.signal })
  } catch (e) {
    clearTimeout(timer)
    if (init?.signal?.aborted) throw e // the caller cancelled: not the server's fault
    fail()
    throw new ServerUnavailable()
  }
  clearTimeout(timer)
  if ([502, 503, 504].includes(res.status)) {
    fail()
    throw new ServerUnavailable()
  }
  ok()
  return res
}

export const isUnavailable = (e: unknown) => e instanceof ServerUnavailable

export function getConnection(): State {
  return state
}

function subscribe(fn: () => void) {
  listeners.add(fn)
  return () => {
    listeners.delete(fn)
  }
}

export function useConnection(): State {
  return useSyncExternalStore(subscribe, getConnection)
}

/** Server qaytganda (uzilishdan keyin birinchi muvaffaqiyatli javob). -> obunani bekor qilish. */
export function onReconnect(fn: () => void) {
  window.addEventListener(RECONNECT_EVENT, fn)
  return () => window.removeEventListener(RECONNECT_EVENT, fn)
}

/** Testlar uchun. */
export function _resetConnection() {
  if (pinger) clearInterval(pinger)
  pinger = null
  state = { fails: 0, offline: false, lastOk: null }
}
