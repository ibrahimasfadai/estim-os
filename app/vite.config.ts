import { rmSync } from 'node:fs'
import { resolve } from 'node:path'
import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv, type Plugin } from 'vite'

// ./dev sets ESTIM_API to api/serve.py's address: the app's /api and /b go to it, so the app and the API share one
// origin and its session cookie, as when serve.py serves the built app. The Host stays the app's, which serve.py
// compares with the Origin of a request that changes anything.
const api = process.env.ESTIM_API
const to = { target: api, changeOrigin: false }

// serve.py gives every file of a build for it to anyone, so that build holds the app and nothing else: not the demo
// projects' pages in public/b, which serve.py gives out from a run, to a session. e2e-live/session.spec.ts checks it.
function appOnly(): Plugin {
  let out = ''
  return {
    name: 'app-only',
    apply: 'build',
    configResolved: (c) => { out = resolve(c.root, c.build.outDir) },
    closeBundle: () => rmSync(resolve(out, 'b'), { recursive: true, force: true }),
  }
}

// https://vite.dev/config/
export default defineConfig(({ mode }) => ({
  plugins: [react(), ...(loadEnv(mode, process.cwd(), 'VITE_').VITE_ESTIM_API ? [appOnly()] : [])],
  server: api ? { proxy: { '/api': to, '/b/': to } } : undefined,
}))
