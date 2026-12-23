import { defineConfig } from '@playwright/test'
import { fileURLToPath } from 'node:url'

/**
 * The app on the product estimators use: ./dev at the repository root, which starts it on invented data.
 *   bun run e2e
 * ESTIM_E2E_PORT moves the run off 8798 while another checkout's run holds it. The pictures are in out/.
 */
const port = Number(process.env.ESTIM_E2E_PORT || 8798)

export default defineConfig({
  testDir: '.',
  outputDir: 'out/results',
  timeout: 60_000,
  workers: 1,
  retries: 0,
  reporter: 'list',
  use: { baseURL: `http://127.0.0.1:${port}`, viewport: { width: 1440, height: 900 }, locale: 'sv-SE', browserName: 'chromium', actionTimeout: 10_000, screenshot: 'only-on-failure' },
  webServer: {
    command: `exec ${JSON.stringify(fileURLToPath(new URL('../../dev', import.meta.url)))} --port ${port}`,
    wait: { stdout: /started in \d+ s/ },
    stdout: 'pipe',
    timeout: 180_000,
    gracefulShutdown: { signal: 'SIGINT', timeout: 60_000 }, // as Ctrl-C: it stops its servers and deletes its folders
  },
})
