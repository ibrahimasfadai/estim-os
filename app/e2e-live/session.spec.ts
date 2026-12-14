// Starts logged out. An invented person gets a link from the owner, chooses a password, logs in, signs a row of the
// invented tender and sees their own name on it, logs out, and is refused the project's page and its files. Two
// invented people use one browser in turn, and neither sends or sees what the other left in it. Every route of the
// server's own table answers 401 to a browser without a session but the ones a log-in needs, and the built app the
// server gives anyone holds no project. The browser keeps pages for Back, as a person's browser does: the full
// Chromium, with Playwright's switch that turns it off left out (its default headless shell never keeps one).
import { test, expect, type Page } from '@playwright/test'
import { readdirSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { addAccount, routes } from './account'
import { API, DIST } from './env'

test.use({ storageState: { cookies: [], origins: [] }, channel: 'chromium', launchOptions: { ignoreDefaultArgs: ['--disable-back-forward-cache'] } })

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

/** A new invented account, logged in from its link in this browser. */
async function newPerson(page: Page, email: string, name: string) {
  const password = crypto.randomUUID()
  await page.goto(addAccount(email, name))
  await choose(page, password)
  await expect(page.getByTestId('me')).toHaveText(name)
  return { email, name, password }
}

async function signOff(page: Page, k: string) {
  await page.getByTestId('krav-flt-all').click()
  await page.getByTestId(`krav-${k}`).click()
  await page.getByTestId(`krav-detail-${k}`).getByRole('button', { name: 'Stämmer', exact: true }).click()
}

const stored = (page: Page, key: string) => page.evaluate((k) => JSON.parse(localStorage.getItem(k) ?? 'null')?.state, key)
const signoffs = async (page: Page, slug = 'brf-lonnen') => (await (await page.request.get(`/api/changes?slug=${slug}`)).text())
  .split('\n').filter(Boolean).map((l) => JSON.parse(l)).filter((c) => c.kind === 'signoff').map((c) => [c.key, c.who])

test('the built app the server gives anyone holds the app and none of the projects compiled into the demo', () => {
  // each folder of public/b holds the pages of a project compiled into the demo app
  const demo = readdirSync(fileURLToPath(new URL('../public/b', import.meta.url)))
  expect(demo.length).toBeGreaterThan(0)
  expect(readdirSync(DIST)).not.toContain('b')
  expect(readdirSync(join(DIST, 'assets')).filter((f) => demo.some((id) => f.startsWith(`${id}-`)))).toEqual([])
})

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
  const email = 'prova@example.com', name = 'Prova Provsson', password = crypto.randomUUID().slice(0, 8) // the shortest taken
  const link = addAccount(email, name)
  await page.goto(link)
  await choose(page, password.slice(0, 7))
  await expect(page.getByTestId('sign-error')).toHaveText('Lösenordet behöver minst 8 tecken.')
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

test('one browser, two people: a change that waits is sent only by who made it, and log-out leaves no project behind', async ({ page }) => {
  const one = await newPerson(page, 'ett@example.com', 'Ett Ettsson')
  await page.goto(`${P}/krav`)
  await signOff(page, 'K6')
  await expect(page.getByTestId('save-status')).toHaveText('Sparat')
  await page.route('**/api/projects/*/changes', (r) => r.abort())
  await signOff(page, 'K4')
  await expect(page.getByTestId('save-status')).toContainText('Inte sparat')
  await page.getByTestId('log-out').click()
  await expect(page.getByRole('heading', { name: 'Logga in' })).toBeVisible()
  expect(await stored(page, 'estim:live')).toEqual(expect.objectContaining({ added: [], proj: {} }))
  const waiting = (await stored(page, 'estim:sync')).outbox
  expect(waiting.map((x: { by: string; change: { key: string } }) => [x.change.key, x.by])).toEqual([['K4', one.email]])

  // the next person sends their own change and not the one that waits, and sees the project as the server has it
  await page.unroute('**/api/projects/*/changes')
  const two = await newPerson(page, 'tva@example.com', 'Två Tvåsson')
  await page.goto(`${P}/krav`)
  await signOff(page, 'K5')
  await expect(page.getByTestId('save-status')).toHaveText('Sparat')
  await expect(page.getByTestId('signoff-by-K5')).toHaveText(two.name)
  await page.getByTestId('krav-K6').click()
  await expect(page.getByTestId('signoff-by-K6')).toHaveText(one.name)
  await page.getByTestId('krav-K4').click()
  await expect(page.getByTestId('krav-detail-K4').getByRole('button', { name: 'Stämmer', exact: true })).toBeVisible()
  expect((await signoffs(page)).filter(([k]) => k === 'K4' || k === 'K5')).toEqual([['K5', two.email]])
  expect((await stored(page, 'estim:sync')).outbox).toEqual(waiting)
  await page.getByTestId('log-out').click()
  await expect(page.getByRole('heading', { name: 'Logga in' })).toBeVisible()

  // the first person logs in again, and their change is sent as theirs
  await page.goto(`${P}/krav`)
  await logIn(page, one.email, one.password)
  await expect(page).toHaveURL(`${P}/krav`)
  await expect.poll(async () => (await signoffs(page)).filter(([k]) => k === 'K4')).toEqual([['K4', one.email]])
  expect((await stored(page, 'estim:sync')).outbox).toEqual([])
})

test('two tabs, two people: a change made in the tab that still shows the first is not stored as the second\'s; it waits for the first to log in', async ({ page }) => {
  const one = await newPerson(page, 'flik@example.com', 'Flik Fliksson')
  await page.goto('/p/kv-linden/krav')
  await expect(page.getByTestId('me')).toHaveText(one.name)
  const other = await page.context().newPage()
  const two = await newPerson(other, 'flik2@example.com', 'Flik Tvåsson')            // the browser's cookie is now theirs

  await signOff(page, 'K1')
  await expect(page).toHaveURL(/\/logga-in\?till=%2Fp%2Fkv-linden%2Fkrav/)
  expect(await signoffs(other, 'kv-linden')).toEqual([])
  const waiting = (await stored(page, 'estim:sync')).outbox
  expect(waiting.map((x: { by: string; change: { key: string } }) => [x.change.key, x.by])).toEqual([['K1', one.email]])
  expect(two.email).not.toBe(one.email)

  await logIn(page, one.email, one.password)
  await expect(page).toHaveURL(/\/p\/kv-linden\/krav/)
  await expect.poll(async () => signoffs(page, 'kv-linden')).toEqual([['K1', one.email]])
  await other.close()
})

test('without a session, a project\'s address draws nothing of the app before the log-in screen', async ({ page }) => {
  // in the project's page, note anything drawn; the log-in screen is held back, so the page has time to draw
  await page.addInitScript(() => {
    if (location.pathname === '/logga-in') return
    new MutationObserver(() => {
      const root = document.getElementById('root')
      if (root?.childNodes.length) sessionStorage.setItem('drawn', root.textContent || root.innerHTML.slice(0, 200))
    }).observe(document, { childList: true, subtree: true })
  })
  await page.route((url) => url.pathname === '/logga-in', async (r) => { await new Promise((ok) => setTimeout(ok, 1500)); await r.continue() })
  await page.goto(`${P}/krav`)
  await expect(page.getByRole('heading', { name: 'Logga in' })).toBeVisible()
  expect(await page.evaluate(() => sessionStorage.getItem('drawn'))).toBeNull()
})

test('when the server does not end the session, the person stays logged in and is told to try again', async ({ page }) => {
  const person = await newPerson(page, 'kvar@example.com', 'Kvar Kvarsson')
  await page.goto(`${P}/krav`)
  await page.route('**/api/logout', (r) => r.fulfill({ status: 503, body: '' }))
  await page.getByTestId('log-out').click()
  await expect(page.getByTestId('toast')).toContainText('Det gick inte att logga ut. Försök igen.')
  await expect(page).toHaveURL(`${P}/krav`)
  await expect(page.getByTestId('me')).toHaveText(person.name)
  await page.unroute('**/api/logout')
  await page.getByTestId('log-out').click()
  await expect(page).toHaveURL('/logga-in')
})

test('after log-out, Back does not show the project the browser kept', async ({ page }) => {
  await newPerson(page, 'bak@example.com', 'Bak Baksson')
  await page.goto(`${P}/krav`)
  await page.getByTestId('krav-flt-all').click()
  await expect(page.getByTestId('krav-K1')).toBeVisible()
  await page.getByTestId('log-out').click()
  await expect(page).toHaveURL('/logga-in')
  await page.goBack()
  await expect(page).toHaveURL(`/logga-in?till=${encodeURIComponent(`${P}/krav`)}`)
  await expect(page.getByTestId('krav-K1')).toHaveCount(0)
})
