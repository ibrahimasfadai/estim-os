// tests/test_membership.py starts the database, API and invented Google accounts.
import { readFileSync } from 'node:fs'
import { chromium, expect } from '@playwright/test'

const { baseURL, first, second, expired, slug, revoke, viewer, standin } = JSON.parse(readFileSync(0, 'utf8'))
const browser = await chromium.launch()
try {
  const context = await browser.newContext({ baseURL })
  const urls = []
  context.on('request', request => urls.push(request.url()))
  async function login(person, link = '/logga-in', refused = false) {
    const page = await context.newPage()
    await page.goto(link)
    await page.getByLabel('E-post', { exact: true }).fill(person.email)
    expect(new URL(page.url()).hash.length).toBe(0)
    if (link.includes('#')) {
      await expect(page.getByText('Du har öppnat en inbjudan.', { exact: false })).toBeVisible()
      await expect(page.getByLabel('Inbjudningskod')).toHaveCount(0)
      const code = new URLSearchParams(new URL(link).hash.slice(1)).get('invitation')
      const stored = await page.evaluate(() => JSON.stringify([localStorage, sessionStorage, history.state]))
      expect(stored.includes(code)).toBe(false)
    }
    await page.getByLabel('Lösenord', { exact: true }).fill(person.password)
    await page.getByRole('button', { name: 'Logga in' }).click()
    if (refused) {
      await expect(page.getByTestId('sign-error')).toContainText('inbjudan')
      await page.close()
    } else await expect(page.getByTestId('me')).toHaveText(person.email)
    return page
  }
  await login(first, `${baseURL}/logga-in#invitation=${expired}`, true)

  // A separate admin browser copies into a test clipboard, never the machine's clipboard.
  const manager = await browser.newContext({ baseURL })
  manager.on('request', request => urls.push(request.url()))
  await manager.addCookies([{ name: 'estim_session', value: revoke.cookie.split('=')[1], url: baseURL }])
  const admin = await manager.newPage()
  await admin.addInitScript(() => Object.defineProperty(navigator, 'clipboard', {
    value: { writeText: async text => {
      if (window.blocked) throw new Error('No clipboard permission')
      window.copied = text
    } },
  }))
  await admin.goto('/projekt')
  const invite = { name: 'Bjud in kollega' }
  const delayLookup = hang => fetch(standin + '/standin', { method: 'POST', body: JSON.stringify({ hang }) })
  async function prepare(blocked) {
    if (blocked) await admin.setViewportSize({ width: 360, height: 720 })
    else await admin.setViewportSize({ width: 1280, height: 800 })
    await admin.evaluate(value => { window.blocked = value }, blocked)
    await admin.getByRole('button', invite).click()
    const dialog = admin.getByRole('dialog', invite)
    const firms = dialog.getByLabel('Företag')
    const close = dialog.getByRole('button', { name: 'Stäng' })
    await expect(firms.locator('option:not([disabled])')).toHaveCount(2)
    await firms.selectOption({ label: 'Norr' })
    if (blocked) {
      await dialog.getByLabel('E-post').fill('missing@example.test')
      await dialog.getByRole('button', { name: 'Skapa länk' }).click()
      await expect(dialog.getByRole('alert')).toContainText('Kontot')
      await expect(close).toBeEnabled()
      await delayLookup(1)
    }
    await dialog.getByLabel('E-post').fill(first.email)
    await dialog.getByRole('button', { name: 'Skapa länk' }).click()
    if (blocked) {
      await admin.keyboard.press('Escape')
      await expect(dialog.getByRole('button', { name: 'Skapar …' })).toBeDisabled()
      await expect(close).toBeDisabled()
      await close.click({ force: true })
    }
    await expect(dialog).toContainText('24 timmar')
    if (blocked) await delayLookup(0)
    await dialog.getByRole('button', { name: 'Kopiera länk' }).click()
    if (!blocked) await expect(dialog.getByRole('status')).toContainText('Kopierad')
    const link = blocked ? await dialog.getByLabel('Kopiera länken manuellt').inputValue() : await admin.evaluate(() => window.copied)
    expect(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true)
    const url = new URL(link)
    expect(url.origin + url.pathname + url.search).toBe(baseURL + '/logga-in')
    const code = new URLSearchParams(url.hash.slice(1)).get('invitation')
    expect(Boolean(code)).toBe(true)
    const stored = await admin.evaluate(() => JSON.stringify([localStorage, sessionStorage]))
    expect(stored.includes(code)).toBe(false)
    await close.click()
    return { link, code }
  }
  const replaced = await prepare(true)
  const invitation = await prepare(false)
  await login(first, replaced.link, true)
  await login(second, invitation.link, true)
  const old = await login(first, invitation.link)
  await expect(old.getByRole('button', invite)).toHaveCount(0)
  await login(first, invitation.link, true)
  for (const code of [expired, replaced.code, invitation.code]) expect(urls.some(url => url.includes(code))).toBe(false)
  await manager.close()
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
  for (const text of [slug, first.email, 'K4', invitation.code]) expect(stored.includes(text)).toBe(false)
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
