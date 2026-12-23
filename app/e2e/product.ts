// What the browser tests share: the invented person and tender, a page that is logged in, the upload, a picture, and a
// word to the two stand-ins. ./dev prints where those listen, and playwright.config.ts puts it in the environment.
import { test as base, expect, type Locator, type Page } from '@playwright/test'
import { fileURLToPath } from 'node:url'

export { expect }
export const EMAIL = 'estimator@example.test'
export const PASSWORD = 'lokal-demo-1'
export const TENDER = 'Kv Granen'
const FOLDER = fileURLToPath(new URL(`../../tests/tender/${TENDER}`, import.meta.url))
/** The tender ./dev uploaded and the worker read. No test changes it. */
export const READ = `/p/${process.env.READ}`

async function say(url: string, what: object): Promise<{ localId: string; sent: { email: string }[] }> {
  const r = await fetch(url, { method: 'POST', body: JSON.stringify(what) })
  if (!r.ok) throw new Error(`${url} answered ${r.status}`)
  return r.json()
}
/** The reading's steps that from now on wait for the model, or get an answer no reading can use. */
export const model = (what: { hold?: string[]; spoil?: string[] }) => say(process.env.MODEL!, what)
/** What Google's log-in service is told (tests/standin_identity.py). */
export const google = (what: object) => say(`${process.env.LOGIN}/standin`, what)

/** What the page shows once it has faded in. A spinner never ends, so nothing waits for one. */
export async function picture(page: Page, name: string) {
  await page.evaluate(() => Promise.all(document.getAnimations()
    .filter((a) => a.effect?.getComputedTiming().endTime !== Infinity).map((a) => a.finished.catch(() => null))))
  await page.screenshot({ path: fileURLToPath(new URL(`./out/${name}.png`, import.meta.url)) })
}

/** The tender's page itself is there, and not only the boxes on it. */
export const drawn = (view: Locator) =>
  expect.poll(() => view.locator('img').first().evaluate((i: HTMLImageElement) => i.naturalWidth)).toBeGreaterThan(0)

export async function logIn(page: Page, email = EMAIL, password = PASSWORD) {
  await page.getByLabel('E-post', { exact: true }).fill(email)
  await page.getByLabel('Lösenord', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Logga in' }).click()
}

/** Choose the tender's folder on the page and press "Läs underlaget". */
export async function send(page: Page) {
  const chooser = page.waitForEvent('filechooser')
  await page.getByRole('button', { name: 'Släpp förfrågningsunderlaget här' }).click()
  await (await chooser).setFiles(FOLDER)
  await page.getByRole('button', { name: 'Läs underlaget' }).click()
}

/** Open an address of a project. A browser new to it meets the reading's summary first, whatever the address. */
export async function open(page: Page, address: string) {
  await page.goto(`${address.split('/', 3).join('/')}/oversikt`)
  await page.getByRole('link', { name: 'Öppna kalkylen' }).click()
  await expect(page.getByTestId('ov-total')).toBeVisible()
  await page.goto(address)
}

/** Type a post's quantity and press a key. The field selects its figure in the frame after it gets the focus, which would
 * take the focus back from a key that comes sooner than any person's. */
export async function type(page: Page, nr: string, quantity: string, key = 'Enter') {
  const field = page.getByTestId(`qty-${nr}`)
  await field.click()
  await field.evaluate(() => new Promise((frame) => requestAnimationFrame(() => requestAnimationFrame(frame))))
  await field.fill(quantity)
  await field.press(key)
}

/** Click what downloads a file, and give the file. */
export async function download(page: Page, testid: string) {
  const file = page.waitForEvent('download')
  await page.getByTestId(testid).click()
  return file
}

/** A tender of the test's own, uploaded and read, with its calculation open: the project's address. */
export async function read(page: Page): Promise<string> {
  await page.goto('/nytt')
  await send(page)
  await page.getByRole('link', { name: 'Öppna kalkylen' }).click({ timeout: 30_000 })
  await expect(page.getByTestId('ov-total')).toBeVisible()
  return new URL(page.url()).pathname.replace('/oversikt', '')
}

/** page is logged in as the estimator, and every page of the test runs under the live site's script policy. */
export const test = base.extend({
  context: async ({ context }, run) => {
    const refused: string[] = []
    context.on('console', (m) => { if (m.text().includes('Content Security Policy')) refused.push(m.text()) })
    await run(context)
    expect(refused, 'what the browser refused under the policy').toEqual([])
  },
  page: async ({ page, baseURL }, run) => {
    const r = await page.request.post('/api/login', { data: { email: EMAIL, password: PASSWORD }, headers: { Origin: baseURL! } })
    expect(r.status()).toBe(200)
    await run(page)
  },
})
