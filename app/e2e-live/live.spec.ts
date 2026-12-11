// The standing rule with the backend on: an estimator's edit is stored by the backend, not only in the browser.
import { test, expect } from '@playwright/test'
import { API } from './env'

test('an edit is in /api/changes and survives cleared browser storage', async ({ browser }) => {
  const first = await browser.newContext()
  const page = await first.newPage()
  await page.goto('/')
  await expect(page.getByText('Brf Lönnen – Laddplatser').first()).toBeVisible()

  await page.goto('/p/brf-lonnen/moment')
  await page.locator('#who').fill('Testare')
  await page.locator('#who').press('Enter')
  await expect(page.getByTestId('mo-total')).toContainText('21 h')
  await page.getByTestId('post-1.1').click()
  await page.getByTestId('time-1.1').fill('2')
  await page.getByTestId('time-1.1').press('Enter')
  await expect(page.getByTestId('mo-total')).toContainText('24 h')
  await expect(page.getByTestId('save-status')).toHaveText('Sparat')

  const log = (await (await fetch(`${API}/api/changes`)).text()).split('\n').filter(Boolean).map((l) => JSON.parse(l))
  expect(log).toEqual([expect.objectContaining({
    slug: 'brf-lonnen', kind: 'override', key: '1.1', value: { t: 2 }, who: 'Testare',
    post: expect.objectContaining({ nr: '1.1', q: 6, unit: 'st', t: 1.5 }),
  })])
  await first.close()

  // a browser with nothing stored: the edit comes from the backend
  const fresh = await browser.newContext()
  const again = await fresh.newPage()
  await again.goto('/p/brf-lonnen/moment')
  await expect(again.getByTestId('mo-total')).toContainText('24 h')
  await expect(again.getByTestId('post-1.1')).toContainText('6 st × 2 h = 12 h')
  await fresh.close()
})
