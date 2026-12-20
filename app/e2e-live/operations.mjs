// The local PostgreSQL test holds dispatch until both viewports show an outstanding reservation.
import { readFileSync } from 'node:fs'
import { chromium, expect } from '@playwright/test'

const { baseURL, cookie, slug, proof } = JSON.parse(readFileSync(0, 'utf8'))
const browser = await chromium.launch()
const issues = []
const timeout = 16_000
try {
  const tabs = await Promise.all([1366, 390].map(async width => {
    const context = await browser.newContext({ baseURL, viewport: { width, height: 844 }, serviceWorkers: 'block' })
    await context.addCookies([{ name: 'estim_session', value: cookie, url: baseURL, httpOnly: true }])
    await context.route('**/*', route => {
      const url = new URL(route.request().url())
      if (url.origin === baseURL) return route.continue()
      issues.push(url.origin)
      return route.abort()
    })
    const page = await context.newPage()
    page.on('pageerror', e => issues.push(e.message))
    await page.goto(`/p/${slug}/oversikt`)
    const reading = page.getByTestId('managed-reading')
    await expect(reading).toContainText('Lång väntan i kön', { timeout })
    await expect(reading.getByText('Avbryt läsningen')).toHaveCount(0)
    await reading.locator('summary').click()
    await reading.getByRole('button', { name: 'Visa driftvy' }).click()
    const dashboard = reading.getByRole('region', { name: 'Driftvy' })
    await expect(dashboard).toContainText('Okänd kostnad · 0')
    return { page, dashboard, width }
  }))
  for (const [label, expected] of [['waiting', 'Reserverat vid utskick · 0 USD (0)'],
    ['held', 'USD (1)'], ['unknown', 'Okänd kostnad · 1']]) {
    for (const { page, dashboard, width } of tabs) {
      await expect(dashboard).toContainText(expected, { timeout })
      if (label === 'held') {
        await expect(dashboard).toContainText('Inga kända belopp')
        await dashboard.getByText('Exakta belopp', { exact: true }).first().click()
        await expect(dashboard.getByText(/Reserverat · [0-9.]+ USD/).first()).toBeVisible()
        await expect(dashboard.getByText(/Reserverat vid utskick · [0-9]+,[0-9]+ USD/).first()).toBeVisible()
      }
      if (label === 'unknown') {
        await expect(dashboard.getByText('Exakta belopp')).toHaveCount(0)
        await expect(dashboard).toContainText('Stäm av fakturan')
        await expect(dashboard).toContainText('Saknat svar · 1')
      }
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
      expect(await page.evaluate(() => JSON.stringify([localStorage, sessionStorage]))).not.toContain('reserved_usd')
      if (proof) await page.screenshot({ path: `${proof}/${width}-${label}.png`, fullPage: true })
    }
    console.log(label)
  }
  for (const { page, dashboard } of tabs) {
    await expect(page.getByRole('heading', { name: 'Logga in' })).toBeVisible({ timeout })
    await expect(dashboard).toHaveCount(0)
  }
  expect(issues).toEqual([])
} finally {
  await browser.close()
}
