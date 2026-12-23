import { defineConfig } from '@playwright/test'
import { fileURLToPath } from 'node:url'

/**
 * The product estimators use, on invented data: ./dev at the repository root, with the app built and served as the live
 * site serves it.
 *   bun run e2e
 * ESTIM_E2E_PORT moves the run off 8798 while another checkout's run holds it. The pictures are in out/.
 */
const port = Number(process.env.ESTIM_E2E_PORT || 8798)

export default defineConfig({
  testDir: '.',
  outputDir: 'out/results',
  timeout: 60_000,
  expect: { timeout: 10_000 },
  workers: 1,
  retries: 0,
  reporter: 'list',
  use: { baseURL: `http://127.0.0.1:${port}`, viewport: { width: 1440, height: 900 }, locale: 'sv-SE', browserName: 'chromium', actionTimeout: 10_000, screenshot: 'only-on-failure' },
  webServer: {
    command: `exec ${JSON.stringify(fileURLToPath(new URL('../../dev', import.meta.url)))} --built --port ${port}`,
    // Playwright gives each named group to the tests as an environment variable (product.ts)
    wait: { stdout: /\/p\/(?<read>\S+)\/oversikt[^]*at (?<model>\S+) \(the model\) and (?<login>\S+) \(the log-in\)[^]*started in \d+ s/ },
    stdout: 'pipe',
    timeout: 180_000,
    gracefulShutdown: { signal: 'SIGINT', timeout: 60_000 }, // as Ctrl-C: it stops its servers and deletes its folders
  },
})
