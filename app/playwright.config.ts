import { defineConfig } from '@playwright/test'
import { BASE_URL, DPR, OUT, VIEWPORT } from './e2e/env'

/**
 * Storyboard run at the demo resolution. Default target is the local preview of dist/
 * (bun run preview); set E2E_URL to run against the deployed app (DEMO_PASSWORD for the gate).
 *   bunx playwright test e2e/storyboard.spec.ts
 *   E2E_URL=https://demo.estim.digital DEMO_PASSWORD=… bunx playwright test
 */
export default defineConfig({
  testDir: 'e2e',
  outputDir: `${OUT}/test-results`,
  timeout: 8 * 60_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [['list'], ['html', { outputFolder: `${OUT}/report`, open: 'never' }]],
  use: {
    baseURL: BASE_URL,
    viewport: VIEWPORT,
    deviceScaleFactor: DPR,
    locale: 'sv-SE',
    timezoneId: 'Europe/Stockholm',
    acceptDownloads: true,
    trace: 'retain-on-failure',
    browserName: 'chromium',
  },
  // Local runs serve the existing dist/ (never builds). Remote runs (E2E_URL) start nothing.
  webServer: process.env.E2E_URL ? undefined : {
    command: 'bunx vite preview --port 4173 --strictPort',
    url: BASE_URL,
    reuseExistingServer: true,
    timeout: 60_000,
  },
})
