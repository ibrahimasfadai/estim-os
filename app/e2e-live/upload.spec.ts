// A tender dropped in the app is read by the real API and pipeline, asking the stand-in AI gateway (tests/standin.py),
// which each test tells what to hold or refuse. The tender in tender/Brf Lönnen is invented: a description, a
// drawing in a format that is not read, and a copy of the description in a folder. The project brf-lonnen exists, so
// each upload is made brf-lonnen-2, -3 ... by the app.
import { test, expect, type Page } from '@playwright/test'
import { fileURLToPath } from 'node:url'
import { GATEWAY } from './env'

const TENDER = fileURLToPath(new URL('./tender/Brf Lönnen', import.meta.url))
const standin = (what: object) => fetch(`${GATEWAY}/standin`, { method: 'POST', body: JSON.stringify(what) })
const now = (page: Page) => page.getByTestId('reading-now')

/** Choose the tender folder on Nytt projekt; the project opens within two seconds. Its slug. */
async function drop(page: Page): Promise<string> {
  await page.goto('/nytt')
  const t0 = Date.now()
  await page.getByTestId('drop-input').setInputFiles(TENDER)
  await expect(page).toHaveURL(/\/p\/brf-lonnen-\d+\/oversikt$/, { timeout: 2_000 })
  await expect(page.getByTestId('reading')).toBeVisible({ timeout: 2_000 - (Date.now() - t0) })
  return /\/p\/([^/]+)\//.exec(page.url())![1]
}

async function noProgress(page: Page) {
  const text = await page.locator('body').innerText()
  expect(text).not.toContain('%')
  for (const s of ['kvar', 'minuter', 'sekunder']) expect(text, s).not.toContain(s)
}

test.afterEach(async () => { await standin({}) })

test('a dropped tender opens at once, says what is read and what is done, keeps its reading through a reload and ends on the result', async ({ page }) => {
  // a project being read has no result: nothing on its screens asks the API for one
  const refused: string[] = []
  page.on('response', (r) => { if (r.status() >= 400) refused.push(`${r.status()} ${r.request().method()} ${r.url()}`) })
  await standin({ hold: ['frame'] })
  const slug = await drop(page)
  await expect(now(page)).toHaveText('Lägger upp kalkylens poster', { timeout: 20_000 })
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Brf Lönnen')
  const record = page.getByTestId('reading-record')
  await expect(record).toContainText('Listade vad underlaget kräver')
  await expect(record).toContainText('Gick igenom 3 filer och läste in 2 sidor')
  const check = page.getByTestId('file-check')
  await expect(check).toContainText('3 filer, 2 sidor · 1 läses inte · 1 dubblett')
  await expect(check.getByTestId('file-row').first()).toHaveText('Plan garage.dwgRitningen är i DWG, som inte läses. Be beställaren om den som PDF.')
  await expect(check).toContainText('Samma fil som Beskrivning.pdf')
  await expect(page.getByTestId('reading-cancel')).toHaveText('Avbryt läsningen')
  await noProgress(page)

  await page.reload()
  await expect(page).toHaveURL(new RegExp(`/p/${slug}/oversikt$`))
  await expect(now(page)).toHaveText('Lägger upp kalkylens poster')
  await expect(page.getByTestId('reading-record')).toContainText('Listade vad underlaget kräver')

  // closed and come back: the list has it as being read and opens its wait screen
  await page.goto('/projekt')
  await expect(page.getByTestId(`list-row-${slug}`)).toContainText('Brf Lönnen')
  await expect(page.getByTestId(`list-row-${slug}`)).toContainText('Läses')
  await page.getByTestId(`list-row-${slug}`).click()
  await expect(now(page)).toHaveText('Lägger upp kalkylens poster')

  await standin({ go: true })
  await expect(page.getByTestId('ov-total')).toBeVisible({ timeout: 30_000 })
  await expect(page.getByTestId('reading')).toHaveCount(0)
  expect(refused).toEqual([])
})

test('a name taken a moment ago is passed by, and a reading cancelled from the screen continues from it to the result', async ({ page }) => {
  // another tab took the first free slug after this one read the list: the API answers 409 and the app takes the next
  let taken = ''
  await page.route('**/api/projects/*?name=*', (route) => {
    if (taken) return route.continue()
    taken = new URL(route.request().url()).pathname.split('/').pop()!
    return route.fulfill({ status: 409, json: { error: 'taken' } })
  })
  await standin({ hold: ['frame'] })
  await drop(page)
  await expect(now(page)).toHaveText('Lägger upp kalkylens poster', { timeout: 20_000 })
  const slug = /\/p\/([^/]+)\//.exec(page.url())![1]
  expect(taken).toMatch(/^brf-lonnen-\d+$/)
  expect(slug).not.toBe(taken)
  await page.getByTestId('reading-cancel').click()
  await expect(now(page)).toHaveText('Läsningen är avbruten')
  await expect(page.getByTestId('reading-note')).toHaveText('Det som redan är läst finns kvar. Du kan fortsätta där den slutade.')
  await expect(page.getByTestId('reading-record')).toContainText('Gick igenom avtalsvillkoren')
  await expect(page.getByTestId('reading-cancel')).toHaveCount(0)
  await page.goto('/projekt')
  await expect(page.getByTestId(`list-row-${slug}`)).toContainText('Avbruten')
  await page.getByTestId(`list-row-${slug}`).click()

  await standin({})
  await page.getByTestId('reading-retry').click()
  await expect(page.getByTestId('ov-total')).toBeVisible({ timeout: 30_000 })
})

test('a reading the AI gateway stops is paused, and can be continued later', async ({ page }) => {
  await standin({ refuse: ['krav'] })
  const slug = await drop(page)
  await expect(now(page)).toHaveText('Läsningen är pausad', { timeout: 20_000 })
  await expect(page.getByTestId('reading-note')).toHaveText('Den kan fortsätta senare. Det som redan är läst finns kvar.')
  await expect(page.getByTestId('reading-retry')).toHaveText('Fortsätt läsa')
  await expect(page.getByTestId('file-check')).toContainText('Plan garage.dwg')
  const text = await page.locator('body').innerText()
  for (const s of ['gräns', 'limit', 'kronor', ' kr', 'kostnad', 'AI-', 'Model requests']) expect(text, s).not.toContain(s)
  await page.goto('/projekt')
  await expect(page.getByTestId(`list-row-${slug}`)).toContainText('Pausad')
})
