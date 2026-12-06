// Owner: U1. Password gate logic, pure and runtime-agnostic (WebCrypto + Fetch API only).
// Used by /middleware.ts (Vercel Routing Middleware) and tested by gate.test.ts.

export const COOKIE = 'estim_auth'
export const MAX_AGE = 60 * 60 * 24 * 30 // 30 days

/** password = the shared login password, secret = the HMAC key for the cookie. */
export interface GateEnv { password?: string; secret?: string }

const enc = new TextEncoder()

async function hmac(secret: string, msg: string): Promise<Uint8Array> {
  const key = await crypto.subtle.importKey('raw', enc.encode(secret), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign'])
  return new Uint8Array(await crypto.subtle.sign('HMAC', key, enc.encode(msg)))
}
const hex = (b: Uint8Array) => Array.from(b, (x) => x.toString(16).padStart(2, '0')).join('')

/** Cookie value: hex HMAC-SHA256(secret, 'v1'). */
export async function authToken(secret: string): Promise<string> {
  return hex(await hmac(secret, 'v1'))
}

/** Constant-time byte comparison (length leaks only through the early false, never content). */
export function equalBytes(a: Uint8Array, b: Uint8Array): boolean {
  if (a.length !== b.length) return false
  let d = 0
  for (let i = 0; i < a.length; i++) d |= a[i] ^ b[i]
  return d === 0
}

/** Constant-time string comparison: both sides are hashed to fixed-length digests first. */
export async function safeEqual(a: string, b: string, secret: string): Promise<boolean> {
  const [x, y] = await Promise.all([hmac(secret, 'cmp:' + a), hmac(secret, 'cmp:' + b)])
  return equalBytes(x, y)
}

export function readCookie(header: string | null, name: string): string | null {
  if (!header) return null
  for (const part of header.split(';')) {
    const i = part.indexOf('=')
    if (i < 0) continue
    if (part.slice(0, i).trim() === name) return decodeURIComponent(part.slice(i + 1).trim())
  }
  return null
}

const ready = (env: GateEnv): env is Required<GateEnv> => !!env.password && !!env.secret

export async function isAuthed(request: Request, env: GateEnv): Promise<boolean> {
  if (!ready(env)) return false
  const got = readCookie(request.headers.get('cookie'), COOKIE)
  if (!got) return false
  return safeEqual(got, await authToken(env.secret), env.secret)
}

export function authCookie(token: string): string {
  return `${COOKIE}=${token}; Path=/; Max-Age=${MAX_AGE}; HttpOnly; Secure; SameSite=Lax`
}

const pageHeaders = { 'content-type': 'text/html; charset=utf-8', 'cache-control': 'no-store', 'x-frame-options': 'DENY', 'referrer-policy': 'no-referrer', 'x-robots-tag': 'noindex' }

/**
 * Decide what to do with a request. Returns a Response to send, or null to let the request through.
 * Missing env vars deny everything (the login page never accepts a password).
 */
export async function gate(request: Request, env: GateEnv): Promise<Response | null> {
  const url = new URL(request.url)
  const authed = await isAuthed(request, env)

  if (url.pathname === '/login') {
    if (request.method === 'POST') {
      let pw = ''
      try { const f = await request.formData(); pw = String(f.get('password') ?? '') } catch { pw = '' }
      if (ready(env) && pw && (await safeEqual(pw, env.password, env.secret))) {
        return new Response(null, { status: 303, headers: { location: '/', 'set-cookie': authCookie(await authToken(env.secret)), 'cache-control': 'no-store' } })
      }
      return new Response(loginPage(true), { status: 401, headers: pageHeaders })
    }
    if (authed) return new Response(null, { status: 303, headers: { location: '/' } })
    return new Response(loginPage(false), { status: 200, headers: pageHeaders })
  }

  if (authed) return null
  const wantsHtml = (request.headers.get('accept') ?? '').includes('text/html') || request.headers.get('sec-fetch-dest') === 'document'
  if ((request.method === 'GET' || request.method === 'HEAD') && wantsHtml) return new Response(request.method === 'HEAD' ? null : loginPage(false), { status: 200, headers: pageHeaders })
  return new Response('Unauthorized', { status: 401, headers: { 'content-type': 'text/plain; charset=utf-8', 'cache-control': 'no-store' } })
}

export function loginPage(error: boolean): string {
  return `<!doctype html>
<html lang="sv">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>Logga in · estim</title>
<link rel="icon" type="image/svg+xml" href="/brand/estim-icon.svg">
<style>
@font-face{font-family:'Outfit Gate';src:url('/fonts/Outfit-Regular.ttf') format('truetype');font-weight:400;font-display:swap}
*{box-sizing:border-box}
html,body{height:100%}
body{margin:0;background:#F6F5F2;color:#17162B;font-family:'Outfit Gate',Outfit,system-ui,-apple-system,'Segoe UI',sans-serif;font-size:15px;-webkit-font-smoothing:antialiased;display:flex;align-items:center;justify-content:center}
main{width:100%;max-width:400px;padding:24px}
.card{background:#fff;border:1px solid #EBEAE6;border-radius:20px;padding:36px 34px 32px}
img{display:block;height:30px;width:auto;margin:0 0 30px}
h1{margin:0 0 22px;font-size:24px;font-weight:400;letter-spacing:-0.015em}
label{display:block;font-size:13.5px;color:#4F4E5B;margin-bottom:7px}
input{width:100%;height:44px;border:1px solid ${error ? '#D39484' : '#E4E3DF'};border-radius:12px;padding:0 14px;font:inherit;font-size:15px;color:#17162B;background:#fff}
input:focus{outline:2px solid #17162B;outline-offset:2px}
button{margin-top:18px;width:100%;height:44px;border:0;border-radius:999px;background:#1F1C3B;color:#fff;font:inherit;font-size:15px;cursor:pointer}
button:hover{background:#2E2A52}
button:focus-visible{outline:2px solid #17162B;outline-offset:2px}
.err{margin:10px 0 0;font-size:13.5px;color:#A35F50}
</style>
</head>
<body>
<main>
<form class="card" method="post" action="/login">
<img src="/brand/estim-wordmark.svg" alt="estim">
<h1>Logga in</h1>
<label for="password">Lösenord</label>
<input id="password" name="password" type="password" autocomplete="current-password" required autofocus${error ? ' aria-invalid="true" aria-describedby="err"' : ''}>
${error ? '<p class="err" id="err" role="alert">Fel lösenord. Försök igen.</p>' : ''}
<button type="submit">Logga in</button>
</form>
</main>
</body>
</html>`
}
