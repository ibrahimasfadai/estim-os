// Every reply of api/serve.py carries a script policy: the app's own scripts run and no other. A policy that refused
// one of the app's own scripts or styles would break the screen it is on, so the screens are opened under it and the
// browser may refuse nothing there: the overview, Underlag with a page open, and an upload to its reading.
import { test, expect } from '@playwright/test'
import { fileURLToPath } from 'node:url'

const TENDER = fileURLToPath(new URL('./tender/Brf Lönnen', import.meta.url))
const P = '/p/brf-lonnen'

test('the overview, Underlag and an upload run under the script policy, and the browser refuses nothing on them', async ({ page }) => {
  const refused: string[] = []
  await page.addInitScript(() => document.addEventListener('securitypolicyviolation', (e) =>
    console.error(`refused by the policy: ${e.effectiveDirective} ${e.blockedURI}`)))
  page.on('console', (m) => { if (m.text().startsWith('refused by the policy')) refused.push(m.text()) })
  const reply = await page.goto(`${P}/oversikt`)
  expect(reply!.headers()['content-security-policy']).toBe("script-src 'self'; frame-ancestors 'none'")
  await expect(page.getByTestId('ov-total')).toBeVisible()
  await page.goto(`${P}/underlag`)
  await page.getByTestId('ul-doc-D1').click()
  await expect(page.getByTestId('source-page')).toBeVisible()
  await page.goto('/nytt')
  await page.getByTestId('drop-input').setInputFiles(TENDER)
  await expect(page.getByTestId('reading')).toBeVisible()
  expect(refused).toEqual([])
})
