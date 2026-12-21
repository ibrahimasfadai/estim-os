// How much of an upload is sent, and the end of its reading told to an estimator who is on another screen: the tab's
// title, and no notification from the browser even where it may show one. The upload and its reading go as in upload.spec.ts, with the invented tender
// in tender/Brf Lönnen and the stand-in AI gateway (tests/standin.py).
import { test, expect, type Page } from '@playwright/test'
import { fileURLToPath } from 'node:url'
import { GATEWAY } from './env'

// the headless shell has no notifications and says each is denied; Chrome's own headless mode shows them
test.use({ channel: 'chromium' })

const TENDER = fileURLToPath(new URL('./tender/Brf Lönnen', import.meta.url))
const standin = (what: object) => fetch(`${GATEWAY}/standin`, { method: 'POST', body: JSON.stringify(what) })
const now = (page: Page) => page.getByTestId('reading-now')

test.afterEach(async () => { await standin({}) })

test('an upload says how much of it is sent, the tab says the reading and its end with the project\'s name on another screen, and the browser shows no notification', async ({ page, context }) => {
  await context.grantPermissions(['notifications'])
  // what the app asks the browser to show
  await page.addInitScript(() => {
    const told: string[] = []
    Object.assign(window, { told })
    window.Notification = class extends Notification {
      constructor(title: string, o?: NotificationOptions) { super(title, o); told.push(`${title}: ${o?.body}`) }
    }
  })
  await standin({ hold: ['frame'] })
  await page.goto('/nytt')
  // a slow line: the browser tells at once that every byte is sent, and its answer comes after the time the line takes
  const cdp = await context.newCDPSession(page)
  const line = (uploadThroughput: number) => cdp.send('Network.emulateNetworkConditions', { offline: false, latency: 0, downloadThroughput: -1, uploadThroughput })
  await line(1_000)
  await page.getByTestId('drop-input').setInputFiles(TENDER)
  await expect(now(page)).toHaveText(/^Laddar upp 3 filer, 100\s%$/)
  await page.screenshot({ path: test.info().outputPath('upload-1440.png'), animations: 'disabled' })
  await expect(page).toHaveTitle('Laddas upp · Brf Lönnen')
  await line(-1)
  await expect(now(page)).toHaveText('Lägger upp kalkylens poster', { timeout: 20_000 })
  await expect(page).toHaveTitle('Läses · Brf Lönnen')
  const slug = /\/p\/([^/]+)\//.exec(page.url())![1]

  await page.getByTestId('nav-projekt').click()
  await expect(page.getByTestId(`list-row-${slug}`)).toContainText('Läses')
  await expect(page).toHaveTitle('Läses · Brf Lönnen')
  await standin({ go: true })
  await expect(page).toHaveTitle('Läst · Brf Lönnen', { timeout: 30_000 })
  expect(await page.evaluate(() => (window as unknown as { told: string[] }).told)).toEqual([])
  await page.screenshot({ path: test.info().outputPath('ended-list-1440.png'), animations: 'disabled' })
  // opened, the project shows its result and the tab has its own name again
  await page.getByTestId(`list-row-${slug}`).click()
  await expect(page.getByTestId('ov-total')).toBeVisible()
  await expect(page).toHaveTitle('estim')
})
