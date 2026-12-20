// tests/test_membership.py starts the database, API and invented Google accounts.
import { readFileSync } from 'node:fs'
import { chromium, expect } from '@playwright/test'

const { baseURL, first, second, invitation, slug, revoke, viewer } = JSON.parse(readFileSync(0, 'utf8'))
const browser = await chromium.launch()
try {
  const context = await browser.newContext({ baseURL })
  async function login(person, code) {
    const page = await context.newPage()
    await page.goto('/logga-in')
    await page.getByLabel('E-post', { exact: true }).fill(person.email)
    await page.getByLabel('Lösenord', { exact: true }).fill(person.password)
    if (code) {
      await page.getByText('Jag har en inbjudan').click()
      await page.getByLabel('Inbjudningskod').fill(code)
    }
    await page.getByRole('button', { name: 'Logga in' }).click()
    await expect(page.getByTestId('me')).toHaveText(person.email)
    return page
  }
  const old = await login(first, invitation)
  await expect(old.getByTestId(`list-row-${slug}`)).toContainText('Firma · Demo')
  await old.goto(`/p/${slug}/anbud`)
  await expect(old.getByTestId('export-btn')).toBeVisible()
  await expect(old.getByTestId('export-xlsx-form')).toBeVisible()
  await old.goto(`/p/${slug}/krav`)
  await old.getByTestId('krav-flt-all').click()
  async function sign(key) {
    await old.getByTestId(`krav-${key}`).click()
    await old.getByTestId(`krav-detail-${key}`).getByRole('button', { name: 'Stämmer', exact: true }).click()
  }
  await sign('K2')
  await expect(old.getByTestId('save-status')).toHaveText('Sparat')
  await old.route('**/changes', route => route.abort())
  await sign('K4')
  await expect(old.getByTestId('save-status')).toContainText('Inte sparat')
  const current = await login(second)
  await expect(old.getByRole('heading', { name: 'Logga in' })).toBeVisible()
  await expect(old.getByTestId('krav-K4')).toHaveCount(0)
  await expect(current.getByTestId(`list-row-${slug}`)).toHaveCount(0)
  await expect(current.getByText('Firma · Demo')).toHaveCount(0)
  expect((await current.request.get(`/api/projects/${slug}`)).status()).toBe(403)
  const stored = await current.evaluate(() => JSON.stringify([localStorage, sessionStorage]))
  for (const text of [slug, first.email, 'K4', invitation]) expect(stored).not.toContain(text)
  const revoked = await fetch(baseURL + revoke.path, {
    method: 'DELETE', headers: { Origin: baseURL, Cookie: revoke.cookie, 'X-Estim-Session': revoke.session },
    body: JSON.stringify({ uid: revoke.uid }),
  })
  expect(revoked.status).toBe(204)
  await current.evaluate(() => window.dispatchEvent(new Event('focus')))
  await expect(current.getByRole('heading', { name: 'Logga in' })).toBeVisible()
  // A new login must include the saved correction (10 instead of 6 at 1.5 h each).
  const readOnly = await login(viewer)
  await expect(readOnly.getByTestId(`list-row-${slug}`)).toContainText('36 h')
  await readOnly.goto(`/p/${slug}/anbud`)
  await expect(readOnly.getByTestId('anbud-doc')).toBeVisible()
  await expect(readOnly.getByTestId('export-btn')).toHaveCount(0)
  await expect(readOnly.getByTestId('export-xlsx-form')).toHaveCount(0)
} finally {
  await browser.close()
}
