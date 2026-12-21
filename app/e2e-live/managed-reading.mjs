// tests/test_managed_reader.py pauses the in-memory provider at planning until this tab has inspected the sources.
import { readFileSync } from 'node:fs'
import { chromium, expect } from '@playwright/test'

const { baseURL, accounts, documents, proof } = JSON.parse(readFileSync(0, 'utf8'))
const browser = await chromium.launch()
const files = documents.map((data, i) => ({ name: `Hus ${i + 1}.pdf`, mimeType: 'application/pdf', buffer: Buffer.from(data, 'base64') }))
const issues = []
const jobs = []
async function session(account, viewport) {
  const context = await browser.newContext({ baseURL, viewport, serviceWorkers: 'block' })
  await context.route('**/*', route => {
    const url = new URL(route.request().url())
    if (url.origin === baseURL || url.protocol === 'blob:') return route.continue()
    issues.push(url.origin)
    return route.abort()
  })
  return login(account, context)
}

async function login(account, context) {
  const page = await context.newPage()
  page.on('pageerror', e => issues.push(e.message))
  await page.goto('/logga-in')
  await page.getByLabel('E-post', { exact: true }).fill(account.email)
  await page.getByLabel('Lösenord', { exact: true }).fill(account.password)
  await page.getByRole('button', { name: 'Logga in' }).click()
  await expect(page.getByRole('button', { name: 'Logga ut' })).toBeVisible()
  return page
}

async function evidence(page, label) {
  const preview = page.getByTestId('requirements-preview')
  await expect(preview).toContainText('2 krav hittills', { timeout: 15_000 })
  await expect(page.getByTestId('tallies-preview')).toContainText('1 rad hittills')
  const screen = page.getByTestId('managed-reading')
  await expect(screen).toContainText('2 krav med kontrollerade citat · 1 preliminär mängd')
  await expect(screen).toContainText('2 av 2 sidor lästa')
  await expect(screen).toContainText('2 av 2 filer kontrollerade')
  const bytes = files.reduce((total, file) => total + file.buffer.length, 0).toLocaleString('sv-SE')
  await expect(screen).toContainText(`${bytes} av ${bytes} byte verifierade`)
  await expect(page.getByTestId('export-btn')).toHaveCount(0)
  await expect(page.getByTestId('search-btn')).toHaveCount(0)
  const link = preview.getByRole('button', { name: /Hus 1.pdf · sida 1/ })
  await link.click()
  const viewer = preview.getByTestId('source-viewer')
  await expect(viewer.locator('[data-focus="true"]')).toBeVisible()
  await expect.poll(() => viewer.locator('img').evaluateAll(imgs => imgs.some(i => i.complete && i.naturalWidth))).toBe(true)
  await expect(viewer).toContainText('300 %')
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  if (proof) await page.screenshot({ path: `${proof}/${label}.png`, fullPage: true })
  await link.click()
}

try {
  for (const [width, height] of [[1366, 880], [390, 844]]) {
    for (const [i, account] of accounts.entries()) {
      const viewport = { width, height }
      const label = `${width}-${i ? 'draft' : 'cancel'}`
      const page = await session(account, viewport)
      await page.goto('/nytt')
      await page.getByTestId('drop-files').setInputFiles(files)
      await page.getByRole('button', { name: 'Skicka för läsning' }).click()
      await expect(page.getByText('Filkontrollen står i kö')).toBeVisible()
      const path = new URL(page.url()).pathname
      const slug = path.split('/')[2]
      console.log('submitted')
      await evidence(page, label + '-early')
      await expect(page.getByText(/Kalkylutkast/)).toHaveCount(0)
      await page.context().setOffline(true)
      await expect(page.getByText(/Kontakten bröts/)).toBeVisible()
      await expect(page.getByTestId('requirements-preview')).toHaveCount(0)
      await page.context().setOffline(false)
      await expect(page.getByTestId('requirements-preview')).toBeVisible()
      if (!i) {
        // First lose the request, then lose the reply to a deliberate retry. No automatic POST.
        let posts = 0
        await page.route('**/cancel', async route => {
          if (++posts === 1) return route.abort()
          expect((await route.fetch()).status()).toBe(202)
          await route.abort()
        })
        await page.getByRole('button', { name: 'Avbryt läsningen' }).click()
        await expect(page.getByRole('alert')).toContainText('Läsningen har inte avbrutits')
        expect(posts).toBe(1)
        if (proof) await page.screenshot({ path: `${proof}/${width}-retry.png`, fullPage: true })
        await page.getByRole('button', { name: 'Försök avbryta igen' }).click()
        await expect(page.getByText('Läsningen är avbruten')).toBeVisible()
        await expect(page.getByRole('button', { name: 'Försök avbryta igen' })).toHaveCount(0)
        expect(posts).toBe(2)
      }
      console.log('inspected')
      const title = i ? 'Utkastet är klart för granskning' : 'Läsningen är avbruten'
      await expect(page.getByText(title)).toBeVisible()
      expect(await page.evaluate(() => JSON.stringify([localStorage, sessionStorage]))).not.toContain('Installera')
      await page.context().close()
      const fresh = await session(account, viewport)
      await fresh.goto('/projekt')
      for (const other of jobs.filter(job => job.i !== i)) await expect(fresh.getByTestId('list-row-' + other.slug)).toHaveCount(0)
      await fresh.getByTestId('list-row-' + slug).click()
      await expect(fresh.getByText(title)).toBeVisible()
      await expect(fresh.getByText('Kalkylutkast · 2 poster')).toHaveCount(i)
      const source = fresh.waitForResponse(r => r.url().includes('/preview/page?') && r.status() === 200)
      await evidence(fresh, label + '-reopened')
      const url = (await source).url()
      // Keep the original open as another tab replaces the login in this browser.
      await fresh.getByTestId('requirements-preview').getByRole('button', { name: /Hus 1.pdf · sida 1/ }).click()
      await expect(fresh.getByTestId('source-viewer')).toBeVisible()
      const current = await login(accounts[1 - i], fresh.context())
      await fresh.evaluate(() => window.dispatchEvent(new Event('focus')))
      await expect(fresh.getByRole('heading', { name: 'Logga in' })).toBeVisible()
      await expect(fresh.getByTestId('managed-reading')).toHaveCount(0)
      const { session: tab } = await (await current.request.get('/api/me')).json()
      expect((await current.request.get(url, { headers: { 'X-Estim-Session': tab } })).status()).toBe(403)
      jobs.push({ i, slug })
      await fresh.context().close()
    }
  }
  expect(issues).toEqual([])
} finally {
  await browser.close()
}
