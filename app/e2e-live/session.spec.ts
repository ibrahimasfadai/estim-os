// Starts logged out. An invented person gets a link from the owner, chooses a password, logs in, signs a row of the
// invented tender and sees their own name on it, logs out, and is refused the project's page and its files. Every
// route of the server's own table answers 401 to a browser without a session but the ones a log-in needs.
import { test, expect, type Page } from '@playwright/test'
import { fileURLToPath } from 'node:url'
import { addAccount, routes } from './account'
import { API } from './env'

test.use({ storageState: { cookies: [], origins: [] } })

const P = '/p/brf-lonnen'
const SHOTS = fileURLToPath(new URL('./out/screens/', import.meta.url))
const SAMPLE: Record<string, string> = { '<slug>': 'brf-lonnen', '<run_id>': '20260101-120000', '<*path>': 'manifest.json' }

async function choose(page: Page, password: string) {
  await page.getByLabel('Nytt lösenord', { exact: true }).fill(password)
  await page.getByLabel('Samma lösenord igen', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Spara och logga in' }).click()
}

async function logIn(page: Page, email: string, password: string) {
  await page.getByLabel('E-post', { exact: true }).fill(email)
  await page.getByLabel('Lösenord', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Logga in' }).click()
}

test('every route answers 401 without a session but log-in, set password and the app\'s files', async ({ request }) => {
  const all = routes()
  expect(all.filter((r) => r.open).map((r) => `${r.method} ${r.pattern}`)).toEqual(['POST /api/login', 'POST /api/password', 'GET /<*path>'])
  for (const { method, pattern } of all.filter((r) => !r.open)) {
    const r = await request.fetch(pattern.split('/').map((w) => SAMPLE[w] ?? w).join('/'), { method, headers: { Origin: API } })
    expect(r.status(), `${method} ${pattern}`).toBe(401)
  }
})

test('the log-in and set-password screens, at desktop and phone width', async ({ page }) => {
  for (const [path, heading, shot] of [['/logga-in', 'Logga in', 'logga-in'], ['/losenord#en-lank-fran-agaren', 'Välj lösenord', 'losenord']]) {
    await page.setViewportSize({ width: 1440, height: 900 })
    await page.goto(path)
    await expect(page.getByRole('heading', { name: heading })).toBeVisible()
    await page.waitForTimeout(3_600) // the mark's intro, 3.4 s in public/brand/estim-icon.svg
    await page.screenshot({ path: `${SHOTS}${shot}-desktop.png` })
    await page.setViewportSize({ width: 390, height: 844 })
    await page.screenshot({ path: `${SHOTS}${shot}-phone.png` })
  }
})

test('a person logs in, signs a row under their own name, logs out and is refused the project and its files', async ({ page }) => {
  const email = 'prova@example.com', name = 'Prova Provsson', password = crypto.randomUUID()
  const link = addAccount(email, name)
  await page.goto(link)
  await choose(page, 'för kort')
  await expect(page.getByTestId('sign-error')).toHaveText('Lösenordet behöver minst 12 tecken.')
  await choose(page, password)
  await expect(page.getByTestId('me')).toHaveText(name)

  // the link is spent
  await page.getByTestId('log-out').click()
  await expect(page).toHaveURL('/logga-in')
  await page.goto(link)
  await choose(page, crypto.randomUUID())
  await expect(page.getByTestId('sign-error')).toContainText('Länken gäller inte längre.')

  // the project's page asks for a log-in and comes back to it after
  await page.goto(`${P}/krav`)
  await expect(page).toHaveURL(`/logga-in?till=${encodeURIComponent(`${P}/krav`)}`)
  await logIn(page, email, `${password}x`)
  await expect(page.getByTestId('sign-error')).toHaveText('Fel e-post eller lösenord.')
  await logIn(page, email, password)
  await expect(page).toHaveURL(`${P}/krav`)

  await page.getByTestId('krav-flt-all').click()
  await page.getByTestId('krav-K2').click()
  await page.getByTestId('krav-detail-K2').getByRole('button', { name: 'Stämmer', exact: true }).click()
  await expect(page.getByTestId('signoff-by-K2')).toHaveText(name)
  await expect(page.getByTestId('save-status')).toHaveText('Sparat')
  await page.reload()                                    // the name comes from the server
  await page.getByTestId('krav-flt-all').click()
  await page.getByTestId('krav-K2').click()
  await expect(page.getByTestId('signoff-by-K2')).toHaveText(name)
  const log = (await (await page.request.get('/api/changes?slug=brf-lonnen')).text()).split('\n').filter(Boolean).map((l) => JSON.parse(l))
  expect(log.at(-1)).toEqual(expect.objectContaining({ kind: 'signoff', key: 'K2', who: email }))

  // logged out, the project, its result and its files are refused, also to the cookie the browser held
  const held = (await page.context().cookies()).find((c) => c.name === 'estim_session')!
  await page.getByTestId('log-out').click()
  await expect(page).toHaveURL('/logga-in')
  await page.goto(`${P}/oversikt`)
  await expect(page).toHaveURL(`/logga-in?till=${encodeURIComponent(`${P}/oversikt`)}`)
  expect((await page.goto('/b/brf-lonnen/manifest.json'))!.status()).toBe(401)
  expect((await page.goto('/api/projects/brf-lonnen'))!.status()).toBe(401)
  await page.context().addCookies([held])
  expect((await page.request.get('/b/brf-lonnen/manifest.json')).status()).toBe(401)
})
