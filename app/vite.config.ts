import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// ./dev sets ESTIM_API to api/serve.py's address: the app's /api and /b go to it, so the app and the API share one
// origin and its session cookie, as when serve.py serves the built app. The Host stays the app's, which serve.py
// compares with the Origin of a request that changes anything.
const api = process.env.ESTIM_API
const to = { target: api, changeOrigin: false }

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: api ? { proxy: { '/api': to, '/b/': to } } : undefined,
})
