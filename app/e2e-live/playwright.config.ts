import { defineConfig } from '@playwright/test'
import { cpSync, existsSync, mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { SESSION } from './account'
import { API, API_PORT, DIST, GATEWAY, GATEWAY_PORT, IDENTITY, IDENTITY_KEY, IDENTITY_PORT, IDENTITY_PROJECT } from './env'

/**
 * The app against a real backend (api/serve.py at the repository root) on a copy of the invented runs in e2e-live/runs.
 *   bun run e2e:live
 * Builds the app with VITE_ESTIM_API=/ into out/dist and starts its own backend, which serves it, on a new scratch dir
 * that holds the copy, the uploaded projects and the state; the stand-in AI gateway (tests/standin.py) that an
 * upload's reading asks; and the stand-in of Google's log-in service (tests/standin_identity.py) that holds the
 * accounts. login.setup.ts logs an invented account in first; out/state.json keeps its session for the other specs.
 * Every server stops at the end.
 */
const here = fileURLToPath(new URL('.', import.meta.url))
const root = join(here, '..')
const repo = join(root, '..')
// made once by the runner; its workers load this file again and inherit the path
const scratch = (process.env.ESTIM_LIVE_STATE ??= mkdtempSync(join(tmpdir(), 'estim-live-')))
const runs = join(scratch, 'runs')
if (!existsSync(runs)) cpSync(join(here, 'runs'), runs, { recursive: true })
const python = join(repo, '.venv/bin/python')
const q = JSON.stringify
const state = join(scratch, 'state')

export default defineConfig({
  testDir: '.',
  outputDir: join(here, 'out', 'results'),
  timeout: 60_000,
  workers: 1,
  retries: 0,
  reporter: 'list',
  use: { baseURL: API, viewport: { width: 1440, height: 900 }, locale: 'sv-SE', browserName: 'chromium' },
  projects: [
    { name: 'login', testMatch: /login\.setup\.ts/ },
    { name: 'live', dependencies: ['login'], use: { storageState: SESSION } },
  ],
  webServer: [
    {
      command: `${q(python)} -I ${q(join(repo, 'tests/standin_identity.py'))} ${IDENTITY_PORT}`,
      port: IDENTITY_PORT,
      reuseExistingServer: false,
      timeout: 30_000,
    },
    {
      command: `${q(python)} -I ${q(join(repo, 'tests/standin.py'))} ${GATEWAY_PORT}`,
      port: GATEWAY_PORT,
      reuseExistingServer: false,
      timeout: 30_000,
    },
    {
      // a SIGTERM to the backend is followed by a new one 2 s later, as when a deploy stops and starts the server
      // (deploy/machine.sh); any other end is the end. api.pid names the backend's process for the spec that stops it.
      command: `bunx vite build --outDir ${q(DIST)} --emptyOutDir && while ${q(python)} -I ${q(join(repo, 'api/serve.py'))} --runs ${q(runs)} --projects ${q(join(scratch, 'projects'))} --state ${q(state)} --app ${q(DIST)} --port ${API_PORT} & echo $! > ${q(join(scratch, 'api.pid'))}; wait $!; [ $? = 143 ]; do sleep 2; done`,
      cwd: root,
      // a reading asks the stand-in, a log-in the stand-in of Google's, and no answer key or address of the owner's data is
      // read
      env: {
        VITE_ESTIM_API: '/', ESTIM_DATA: scratch, AI_GATEWAY_URL: GATEWAY, AI_GATEWAY_TOKEN: 'e2e-live',
        GOOGLE_CLOUD_PROJECT: IDENTITY_PROJECT, IDENTITY_API_KEY: IDENTITY_KEY, IDENTITY_URL: IDENTITY, GCE_METADATA_HOST: new URL(IDENTITY).host,
      },
      url: `${API}/logga-in`,
      reuseExistingServer: false,
      timeout: 90_000,
    },
  ],
})
