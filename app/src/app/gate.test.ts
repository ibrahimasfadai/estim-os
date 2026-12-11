// Owner: U1. bun test src/app/gate.test.ts
// @ts-ignore bun:test types are not installed for the app tsconfig
import { describe, expect, test } from 'bun:test'
import { COOKIE, MAX_AGE, authCookie, authToken, equalBytes, gate, isAuthed, loginPage, readCookie, safeEqual } from './gate'

const env = { password: 'rätt-lösen 7', secret: 'test-secret-123' }
const req = (path: string, init: RequestInit & { cookie?: string; html?: boolean } = {}) => {
  const h = new Headers(init.headers)
  if (init.cookie) h.set('cookie', init.cookie)
  if (init.html !== false) h.set('accept', 'text/html,application/xhtml+xml')
  return new Request('https://gate.test' + path, { ...init, headers: h })
}
const form = (pw: string) => new URLSearchParams({ password: pw })

describe('token and comparison', () => {
  test('authToken is hex HMAC-SHA256(secret, "v1")', async () => {
    const t = await authToken(env.secret)
    expect(t).toMatch(/^[0-9a-f]{64}$/)
    const { createHmac } = await import('node:crypto')
    expect(t).toBe(createHmac('sha256', env.secret).update('v1').digest('hex'))
  })
  test('equalBytes and safeEqual', async () => {
    expect(equalBytes(new Uint8Array([1, 2]), new Uint8Array([1, 2]))).toBe(true)
    expect(equalBytes(new Uint8Array([1, 2]), new Uint8Array([1, 3]))).toBe(false)
    expect(equalBytes(new Uint8Array([1]), new Uint8Array([1, 2]))).toBe(false)
    expect(await safeEqual('abc', 'abc', 's')).toBe(true)
    expect(await safeEqual('abc', 'abcd', 's')).toBe(false)
    expect(await safeEqual('', 'x', 's')).toBe(false)
  })
  test('readCookie', () => {
    expect(readCookie('a=1; estim_auth=xyz; b=2', COOKIE)).toBe('xyz')
    expect(readCookie('estim_authx=1', COOKIE)).toBe(null)
    expect(readCookie(null, COOKIE)).toBe(null)
  })
  test('cookie attributes', () => {
    const c = authCookie('t')
    for (const part of ['estim_auth=t', 'Path=/', `Max-Age=${MAX_AGE}`, 'HttpOnly', 'Secure', 'SameSite=Lax']) expect(c).toContain(part)
    expect(MAX_AGE).toBe(2592000)
  })
})

describe('gate', () => {
  test('GET without cookie -> 200 login page', async () => {
    const r = await gate(req('/'), env)
    expect(r?.status).toBe(200)
    const html = await r!.text()
    for (const s of ['Logga in', 'Lösenord', '/brand/estim-wordmark.svg', 'action="/login"']) expect(html).toContain(s)
    expect(html).not.toContain('Fel lösenord')
    expect(r!.headers.get('cache-control')).toBe('no-store')
  })
  test('deep link without cookie -> login page too', async () => {
    expect((await gate(req('/p/kolven/oversikt'), env))?.status).toBe(200)
  })
  test('asset request without cookie -> 401, not HTML', async () => {
    const r = await gate(req('/assets/index.js', { html: false }), env)
    expect(r?.status).toBe(401)
  })
  test('POST /login with the right password -> 303 to / with the auth cookie', async () => {
    const r = await gate(req('/login', { method: 'POST', body: form(env.password) }), env)
    expect(r?.status).toBe(303)
    expect(r!.headers.get('location')).toBe('/')
    const sc = r!.headers.get('set-cookie')!
    expect(sc).toContain(`${COOKIE}=${await authToken(env.secret)}`)
    expect(sc).toContain('HttpOnly')
  })
  test('POST /login with a wrong password -> error page, no cookie', async () => {
    const r = await gate(req('/login', { method: 'POST', body: form('fel') }), env)
    expect(r?.status).toBe(401)
    expect(r!.headers.get('set-cookie')).toBe(null)
    expect(await r!.text()).toContain('Fel lösenord. Försök igen.')
  })
  test('POST /login with an empty body -> error page', async () => {
    const r = await gate(req('/login', { method: 'POST' }), env)
    expect(r?.status).toBe(401)
  })
  test('valid cookie -> passes through; /login redirects home', async () => {
    const cookie = `${COOKIE}=${await authToken(env.secret)}`
    expect(await gate(req('/', { cookie }), env)).toBe(null)
    expect(await gate(req('/assets/x.js', { cookie, html: false }), env)).toBe(null)
    expect(await isAuthed(req('/', { cookie }), env)).toBe(true)
    const r = await gate(req('/login', { cookie }), env)
    expect(r?.status).toBe(303)
  })
  test('forged or stale cookie -> login page', async () => {
    expect((await gate(req('/', { cookie: `${COOKIE}=${'0'.repeat(64)}` }), env))?.status).toBe(200)
    const other = `${COOKIE}=${await authToken('another-secret')}`
    expect((await gate(req('/', { cookie: other }), env))?.status).toBe(200)
  })
  test('missing env vars deny everything', async () => {
    for (const e of [{}, { password: 'x' }, { secret: 'y' }]) {
      const r = await gate(req('/login', { method: 'POST', body: form('x') }), e)
      expect(r?.status).toBe(401)
      expect(r!.headers.get('set-cookie')).toBe(null)
      expect((await gate(req('/'), e))?.status).toBe(200)
    }
    // without a secret no cookie passes, not even one made with the real secret
    const cookie = `${COOKIE}=${await authToken(env.secret)}`
    expect((await gate(req('/', { cookie }), { password: 'x' }))?.status).toBe(200)
  })
  test('error page marks the field', () => {
    expect(loginPage(true)).toContain('aria-invalid="true"')
  })
})
