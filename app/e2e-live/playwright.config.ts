import { defineConfig } from '@playwright/test'
import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { API, API_PORT, APP, APP_PORT } from './env'

/**
 * The app against a real backend (api/serve.py at the repository root) on the invented runs in e2e-live/runs.
 *   bun run e2e:live
 * Starts its own backend on a new scratch state dir, builds the app with VITE_ESTIM_API into out/dist and serves it,
 * and stops both servers at the end. With WALK_RUNS set (by ./walk) the backend serves that folder and only
 * walk.spec.ts runs.
 */
const here = fileURLToPath(new URL('.', import.meta.url))
const root = join(here, '..')
const repo = join(root, '..')
const walk = process.env.WALK_RUNS
const show = !!process.env.WALK_SHOW   // ./walk --show: a visible browser, slowed down so a person can follow it
const runs = walk || join(here, 'runs')
// made once by the runner; its workers load this file again and inherit the path
const state = (process.env.ESTIM_LIVE_STATE ??= mkdtempSync(join(tmpdir(), 'estim-live-')))
const dist = join(here, 'out', 'dist')
const q = JSON.stringify

export default defineConfig({
  testDir: '.',
  ...(walk && { testMatch: 'walk.spec.ts' }),
  outputDir: join(here, 'out', 'results'),
  timeout: 60_000,
  workers: 1,
  retries: 0,
  reporter: 'list',
  use: {
    baseURL: APP, viewport: { width: 1440, height: 900 }, locale: 'sv-SE', browserName: 'chromium',
    headless: !show, launchOptions: { slowMo: show ? 120 : 0 },
    video: walk ? { mode: 'on', size: { width: 1440, height: 900 } } : 'off',
  },
  webServer: [
    {
      command: `${q(join(repo, '.venv/bin/python'))} -I ${q(join(repo, 'api/serve.py'))} --runs ${q(runs)} --state ${q(state)} --port ${API_PORT}`,
      url: `${API}/api/projects`,
      stderr: walk ? 'ignore' : 'pipe',
      reuseExistingServer: false,
      timeout: 30_000,
    },
    {
      command: `bunx vite build --outDir ${q(dist)} --emptyOutDir && bunx vite preview --outDir ${q(dist)} --host 127.0.0.1 --port ${APP_PORT} --strictPort`,
      cwd: root,
      env: { VITE_ESTIM_API: API },
      url: APP,
      stderr: walk ? 'ignore' : 'pipe',
      reuseExistingServer: false,
      timeout: 60_000,
    },
  ],
})
