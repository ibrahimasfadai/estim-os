import { defineConfig } from '@playwright/test'
import { cpSync, existsSync, mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { API, API_PORT, APP, APP_PORT, GATEWAY, GATEWAY_PORT } from './env'

/**
 * The app against a real backend (api/serve.py at the repository root) on a copy of the invented runs in e2e-live/runs.
 *   bun run e2e:live
 * Starts its own backend on a new scratch dir, which holds the copy, the uploaded projects and the state; the stand-in
 * AI gateway (tests/standin.py) that an upload's reading asks; builds the app with VITE_ESTIM_API into out/dist and
 * serves it; and stops every server at the end.
 */
const here = fileURLToPath(new URL('.', import.meta.url))
const root = join(here, '..')
const repo = join(root, '..')
// made once by the runner; its workers load this file again and inherit the path
const scratch = (process.env.ESTIM_LIVE_STATE ??= mkdtempSync(join(tmpdir(), 'estim-live-')))
const runs = join(scratch, 'runs')
if (!existsSync(runs)) cpSync(join(here, 'runs'), runs, { recursive: true })
const python = join(repo, '.venv/bin/python')
const dist = join(here, 'out', 'dist')
const q = JSON.stringify

export default defineConfig({
  testDir: '.',
  outputDir: join(here, 'out', 'results'),
  timeout: 60_000,
  workers: 1,
  retries: 0,
  reporter: 'list',
  use: { baseURL: APP, viewport: { width: 1440, height: 900 }, locale: 'sv-SE', browserName: 'chromium' },
  webServer: [
    {
      command: `${q(python)} -I ${q(join(repo, 'tests/standin.py'))} ${GATEWAY_PORT}`,
      port: GATEWAY_PORT,
      reuseExistingServer: false,
      timeout: 30_000,
    },
    {
      command: `${q(python)} -I ${q(join(repo, 'api/serve.py'))} --runs ${q(runs)} --projects ${q(join(scratch, 'projects'))} --state ${q(join(scratch, 'state'))} --port ${API_PORT}`,
      // a reading asks the stand-in, and no answer key or address of the owner's data is read
      env: { ESTIM_DATA: scratch, AI_GATEWAY_URL: GATEWAY, AI_GATEWAY_TOKEN: 'e2e-live' },
      url: `${API}/api/projects`,
      reuseExistingServer: false,
      timeout: 30_000,
    },
    {
      command: `bunx vite build --outDir ${q(dist)} --emptyOutDir && bunx vite preview --outDir ${q(dist)} --host 127.0.0.1 --port ${APP_PORT} --strictPort`,
      cwd: root,
      env: { VITE_ESTIM_API: API },
      url: APP,
      reuseExistingServer: false,
      timeout: 60_000,
    },
  ],
})
