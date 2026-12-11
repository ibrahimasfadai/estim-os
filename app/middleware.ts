// Owner: U1. Vercel Routing Middleware (non-Next project): password gate in front of the whole app.
// Env: DEMO_PASSWORD, AUTH_SECRET. Missing either -> every request is denied.
import { next } from '@vercel/functions'
import { gate } from './src/app/gate.js'

export const config = {
  // Everything except the brand marks, fonts and favicon (the login page needs them).
  matcher: ['/((?!brand/|fonts/|favicon).*)'],
}

export default async function middleware(request: Request): Promise<Response> {
  const res = await gate(request, { password: process.env.DEMO_PASSWORD, secret: process.env.AUTH_SECRET })
  return res ?? next()
}
