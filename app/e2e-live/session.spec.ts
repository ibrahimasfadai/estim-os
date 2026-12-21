// Starts logged out. The owner adds an invented person in Google's console, played by the stand-in log-in service; the
// person logs in, a wrong password and an email with no account are refused, they sign a row of the invented tender and
// see their own email on it, log out, and are refused the project's page and its files. A person without a password
// asks Google for its email from the log-in screen, sets one on Google's page and logs in with it. A person the owner
// blocks is out within a minute, and while Google does not answer the log-in screen says so and never "wrong password".
// Two invented people use one browser in turn, and neither sends or sees what the other left in it. Every route of the
// server's own table answers 401 to a browser without a session but the ones a log-in needs, and the built app the
// server gives anyone holds no project. The browser keeps pages for Back, as a person's browser does: the full
// Chromium, with Playwright's switch that turns it off left out (its default headless shell never keeps one).
import { test, expect, type Page } from '@playwright/test'
import { readdirSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { addAccount, google, routes } from './account'
import { API, DIST } from './env'

test.use({ storageState: { cookies: [], origins: [] }, channel: 'chromium', launchOptions: { ignoreDefaultArgs: ['--disable-back-forward-cache'] } })

const P = '/p/brf-lonnen'
const SHOTS = fileURLToPath(new URL('./out/screens/', import.meta.url))
const SAMPLE: Record<string, string> = { '<firm>': crypto.randomUUID(), '<slug>': 'brf-lonnen', '<run_id>': '20260101-120000', '<*path>': 'manifest.json' }
const WRONG = 'Fel e-post eller lösenord.'
const NO_ANSWER = 'Googles inloggning svarar inte just nu'
const RECHECK = 60_000 // api/identity.py RECHECK: Google confirms a session at most a minute before a request

async function logIn(page: Page, email: string, password: string) {
  await page.getByLabel('E-post', { exact: true }).fill(email)
  await page.getByLabel('Lösenord', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Logga in' }).click()
}

/** A new invented account the owner adds in Google's console, logged in on the log-in screen of this browser. */
async function newPerson(page: Page, email: string) {
  const password = await addAccount(email)
  await page.goto('/logga-in')
  await logIn(page, email, password)
  await expect(page.getByTestId('me')).toHaveText(email)
  return { email, password }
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

test('every route answers 401 without a session but log-in, the email that sets a password and the app\'s files', async ({ request }) => {
  const all = routes()
  expect(all.filter((r) => r.open).map((r) => `${r.method} ${r.pattern}`)).toEqual(['POST /api/login', 'POST /api/reset', 'GET /<*path>'])
  for (const { method, pattern } of all.filter((r) => !r.open)) {
    const r = await request.fetch(pattern.split('/').map((w) => SAMPLE[w] ?? w).join('/'), { method, headers: { Origin: API } })
    expect(r.status(), `${method} ${pattern}`).toBe(401)
  }
})

test('the log-in screen and its step that asks for Google\'s email, at desktop and phone width', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/logga-in')
  await expect(page.getByRole('heading', { name: 'Logga in' })).toBeVisible()
  await page.waitForTimeout(3_600) // the mark's intro, 3.4 s in public/brand/estim-icon.svg
  for (const [heading, shot] of [['Logga in', 'logga-in'], ['Välj lösenord', 'valj-losenord']]) {
    if (heading !== 'Logga in') await page.getByTestId('forgot').click()
    await page.setViewportSize({ width: 1440, height: 900 })
    await expect(page.getByRole('heading', { name: heading })).toBeVisible()
    await page.screenshot({ path: `${SHOTS}${shot}-desktop.png` })
    await page.setViewportSize({ width: 390, height: 844 })
    await page.screenshot({ path: `${SHOTS}${shot}-phone.png` })
  }
})

test('a person the owner added logs in, signs a row under their own email, logs out and is refused the project and its files', async ({ page }) => {
  const email = 'prova@example.com'
  const password = await addAccount(email)

  // the project's page asks for a log-in and comes back to it after
  await page.goto(`${P}/krav`)
  await expect(page).toHaveURL(`/logga-in?till=${encodeURIComponent(`${P}/krav`)}`)
  await logIn(page, email, `${password}x`)
  await expect(page.getByTestId('sign-error')).toHaveText(WRONG)
  await logIn(page, 'ingen@example.com', password)
  await expect(page.getByTestId('sign-error')).toHaveText(WRONG)
  await logIn(page, email, password)
  await expect(page).toHaveURL(`${P}/krav`)
  await expect(page.getByTestId('me')).toHaveText(email)

  await signOff(page, 'K2')
  await expect(page.getByTestId('signoff-by-K2')).toHaveText(email)
  await expect(page.getByTestId('save-status')).toHaveText('Sparat')
  await page.reload()                                    // who comes from the server
  await page.getByTestId('krav-flt-all').click()
  await page.getByTestId('krav-K2').click()
  await expect(page.getByTestId('signoff-by-K2')).toHaveText(email)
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

test('a person without a password asks Google for its email on the log-in screen, sets one on Google\'s page and logs in with it', async ({ page }) => {
  const email = 'forsta@example.com'
  await addAccount(email)                                 // the owner's own password, which no one is told
  const before = (await google()).sent.length
  await page.goto('/logga-in')
  await page.getByTestId('forgot').click()
  await expect(page.getByRole('heading', { name: 'Välj lösenord' })).toBeVisible()
  await expect(page.getByText('minst 8 tecken')).toBeVisible()
  for (const asked of ['ingen@example.com', email]) {     // an email with no account is answered alike
    await page.getByLabel('E-post', { exact: true }).fill(asked)
    await page.getByRole('button', { name: 'Skicka mejlet' }).click()
    await expect(page.getByTestId('reset-sent')).toContainText(`Om ${asked} har ett konto har Google skickat mejlet dit.`)
  }
  expect((await google()).sent.slice(before)).toEqual([{ email, locale: 'sv' }])

  const chosen = crypto.randomUUID()
  await google({ follow: { email, password: chosen } })   // the person follows the link and sets a password there
  await page.getByTestId('to-log-in').click()
  await expect(page.getByLabel('E-post', { exact: true })).toHaveValue(email)
  await page.getByLabel('Lösenord', { exact: true }).fill(chosen)
  await page.getByRole('button', { name: 'Logga in' }).click()
  await expect(page.getByTestId('me')).toHaveText(email)
})

test('a person the owner blocks in Google\'s console is out within a minute, and told so at the log-in', async ({ page }) => {
  test.setTimeout(3 * RECHECK)
  const person = await newPerson(page, 'sparrad@example.com')
  await page.goto(`${P}/krav`)
  await expect(page.getByTestId('me')).toHaveText(person.email)
  await google({ block: person.email })
  const blocked = Date.now()
  await expect(async () => {
    await page.reload()
    await expect(page).toHaveURL(/\/logga-in\?till=/, { timeout: 2_000 })
  }).toPass({ timeout: RECHECK + 15_000, intervals: [5_000] })
  expect(Date.now() - blocked).toBeLessThan(RECHECK + 10_000)
  await logIn(page, person.email, person.password)
  await expect(page.getByTestId('sign-error')).toHaveText('Kontot är spärrat. Fråga den som gav dig kontot.')
})

test('when Google does not answer, the log-in screen says so and never that the password is wrong', async ({ page }) => {
  const email = 'avbrott@example.com'
  const password = await addAccount(email)
  await page.goto('/logga-in')
  await google({ outage: true })
  try {
    for (const tried of [password, `${password}x`]) {
      await logIn(page, email, tried)
      await expect(page.getByTestId('sign-error')).toContainText(NO_ANSWER)
    }
    await page.getByTestId('forgot').click()
    await page.getByRole('button', { name: 'Skicka mejlet' }).click()
    await expect(page.getByTestId('sign-error')).toContainText(`${NO_ANSWER}, så inget mejl skickades.`)
    await page.getByTestId('to-log-in').click()
  } finally {
    await google({ outage: false })
  }
  await logIn(page, email, password)
  await expect(page.getByTestId('me')).toHaveText(email)
})

test('one browser, two people: a change that waits is sent only by who made it, and log-out leaves no project behind', async ({ page }) => {
  const one = await newPerson(page, 'ett@example.com')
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
  const two = await newPerson(page, 'tva@example.com')
  await page.goto(`${P}/krav`)
  await signOff(page, 'K5')
  await expect(page.getByTestId('save-status')).toHaveText('Sparat')
  await expect(page.getByTestId('signoff-by-K5')).toHaveText(two.email)
  await page.getByTestId('krav-K6').click()
  await expect(page.getByTestId('signoff-by-K6')).toHaveText(one.email)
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
  const one = await newPerson(page, 'flik@example.com')
  await page.goto('/p/kv-linden/krav')
  await expect(page.getByTestId('me')).toHaveText(one.email)
  const other = await page.context().newPage()
  const two = await newPerson(other, 'flik2@example.com')                     // the browser's cookie is now theirs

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

test('when the server does not end the session, the person stays logged in and is told so until they close the message', async ({ page }) => {
  const person = await newPerson(page, 'kvar@example.com')
  await page.clock.install()
  await page.goto(`${P}/krav`)
  await page.route('**/api/logout', (r) => r.fulfill({ status: 503, body: '' }))
  await page.getByTestId('log-out').click()
  await expect(page.getByTestId('toast')).toHaveText('Du är fortfarande inloggad.')
  // the toast stays until its × closes it
  await page.clock.fastForward('00:30')
  await expect(page.getByTestId('toast')).toBeVisible()
  await page.getByRole('button', { name: 'Stäng' }).click()
  await expect(page.getByTestId('toast')).toHaveCount(0)
  await expect(page).toHaveURL(`${P}/krav`)
  await expect(page.getByTestId('me')).toHaveText(person.email)
  await page.unroute('**/api/logout')
  await page.getByTestId('log-out').click()
  await expect(page).toHaveURL('/logga-in')
})

test('after log-out, Back does not show the project the browser kept', async ({ page }) => {
  await newPerson(page, 'bak@example.com')
  await page.goto(`${P}/krav`)
  await page.getByTestId('krav-flt-all').click()
  await expect(page.getByTestId('krav-K1')).toBeVisible()
  await page.getByTestId('log-out').click()
  await expect(page).toHaveURL('/logga-in')
  await page.goBack()
  await expect(page).toHaveURL(`/logga-in?till=${encodeURIComponent(`${P}/krav`)}`)
  await expect(page.getByTestId('krav-K1')).toHaveCount(0)
})
