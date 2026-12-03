// Server bilan aloqa: 3 ta ketma-ket muvaffaqiyatsiz so'rovdan keyingina "oflayn"; 10 s timeout; muvaffaqiyatli javob
// holatni tiklaydi va "server:qaytdi" hodisasini chiqaradi (sahifalar yangilanadi). node --test.
import { test, beforeEach } from 'node:test'
import assert from 'node:assert/strict'

;(globalThis as unknown as { window: EventTarget }).window = new EventTarget()
const conn = await import('../src/lib/connection.ts')

type Fetch = typeof fetch
const setFetch = (f: (url: string, init?: RequestInit) => Promise<Response>) => {
  globalThis.fetch = f as unknown as Fetch
}
const down = () => setFetch(() => Promise.reject(new TypeError('Failed to fetch')))
const up = () => setFetch(() => Promise.resolve(new Response('{}', { status: 200 })))

beforeEach(() => conn._resetConnection())

test('bitta yoki ikkita muvaffaqiyatsiz so\'rov "oflayn" emas; uchinchisi oflayn', async () => {
  down()
  for (let i = 1; i <= 3; i++) {
    await assert.rejects(conn.apiFetch('/api/x'), conn.ServerUnavailable)
    assert.equal(conn.getConnection().offline, i >= conn.FAILS_TO_OFFLINE, `urinish ${i}`)
  }
  assert.equal(conn.FAILS_TO_OFFLINE, 3)
})

test("proksi 502/503/504 ham aloqa xatosi; 500 esa server javobi (oflayn emas)", async () => {
  setFetch(() => Promise.resolve(new Response('', { status: 502 })))
  await assert.rejects(conn.apiFetch('/api/x'), conn.ServerUnavailable)
  setFetch(() => Promise.resolve(new Response('', { status: 500 })))
  const r = await conn.apiFetch('/api/x')
  assert.equal(r.status, 500)
  assert.equal(conn.getConnection().fails, 0)
})

test("server qaytdi: holat tiklanadi, 'server:qaytdi' hodisasi bir marta, oxirgi yangilanish vaqti bor", async () => {
  down()
  for (let i = 0; i < 3; i++) await conn.apiFetch('/api/x').catch(() => null)
  assert.equal(conn.getConnection().offline, true)
  let events = 0
  const off = conn.onReconnect(() => events++)
  up()
  await conn.apiFetch('/api/x')
  await conn.apiFetch('/api/x')
  off()
  assert.equal(conn.getConnection().offline, false)
  assert.equal(events, 1)
  assert.ok(conn.getConnection().lastOk)
  conn._resetConnection()
})

test('10 s timeout: javob bermagan so\'rov uziladi va xato sanaladi', async () => {
  assert.equal(conn.TIMEOUT_MS, 10_000)
  setFetch((_u, init) => new Promise((_ok, bad) => init?.signal?.addEventListener('abort', () => bad(new Error('aborted')))))
  const { mock } = await import('node:test')
  mock.timers.enable({ apis: ['setTimeout'] })
  const p = conn.apiFetch('/api/sekin')
  mock.timers.tick(10_000)
  await assert.rejects(p, conn.ServerUnavailable)
  mock.timers.reset()
  assert.equal(conn.getConnection().fails, 1)
})
