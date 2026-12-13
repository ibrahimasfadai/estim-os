import { test, expect, type Page } from '@playwright/test'
import { fileURLToPath } from 'node:url'
import { GATEWAY } from './env'

const TENDER = fileURLToPath(new URL('./tender/Brf Lönnen', import.meta.url))
const SHOTS = fileURLToPath(new URL('./out/screens/', import.meta.url))
const NAME = 'Brf Lönnen'
const standin = (what: object) => fetch(`${GATEWAY}/standin`, { method: 'POST', body: JSON.stringify(what) })

test.afterEach(async () => { await standin({ go: true }); await standin({}) })

async function drop(page: Page): Promise<string> {
  await page.goto('/nytt')
  await page.getByTestId('drop-input').setInputFiles(TENDER)
  await expect(page).toHaveURL(/\/p\/brf-lonnen-\d+\/oversikt$/, { timeout: 10_000 })
  return /\/p\/([^/]+)\//.exec(page.url())![1]
}

async function askToRemove(page: Page, slug: string) {
  await page.goto('/projekt')
  await page.getByTestId(`delete-${slug}`).click()
  await expect(page.getByTestId('delete-dialog')).toBeVisible()
}

const stored = (page: Page, key: string) => page.evaluate((k) => JSON.parse(localStorage.getItem(k) ?? 'null')?.state, key)
const changesOf = async (page: Page, slug: string) =>
  (await (await page.request.get(`/api/changes?slug=${slug}`)).text()).split('\n').filter(Boolean).map((l) => JSON.parse(l))

test('a project is removed by typing its name, its result, files and changes are gone, and a change sent late is dropped', async ({ page }) => {
  const slug = await drop(page)
  await expect(page.getByTestId('ov-total')).toBeVisible({ timeout: 30_000 })
  await page.goto(`/p/${slug}/underlag`)
  await page.getByTestId('missing-open').click()
  await page.getByLabel('Vad saknas?').fill('Ritning över elcentralen saknas')
  await page.getByRole('button', { name: 'Spara' }).click()
  await expect(page.getByTestId('save-status')).toHaveText('Sparat')
  expect((await changesOf(page, slug)).map((c) => c.value)).toEqual([{ text: 'Ritning över elcentralen saknas' }])
  expect((await page.request.get(`/b/${slug}/manifest.json`)).status()).toBe(200)
  const other = await page.context().newPage()
  await other.goto(`/p/${slug}/underlag`)
  await expect(other.getByTestId('missing-open')).toBeVisible()

  await askToRemove(page, slug)
  const dialog = page.getByTestId('delete-dialog')
  await expect(dialog.getByRole('heading')).toHaveText(`Ta bort ${NAME}?`)
  await expect(page.getByTestId('delete-what')).toHaveText('Underlaget, resultatet och alla ändringar i projektet tas bort för gott. Det går inte att ångra.')
  await expect(page.getByTestId('delete-beyond')).toHaveText('Läsningens kopior av filerna raderas 7 dagar efter att de skickades. En säkerhetskopia gjord före borttagningen har kvar ändringarna tills den själv raderas.')
  await expect(page.getByTestId('delete-confirm')).toBeDisabled()
  await page.getByTestId('delete-name').fill(NAME)
  await page.screenshot({ path: `${SHOTS}ta-bort-desktop.png`, animations: 'disabled' })
  await page.setViewportSize({ width: 390, height: 844 })
  await expect(page.getByTestId('delete-confirm')).toBeInViewport()
  await page.screenshot({ path: `${SHOTS}ta-bort-phone.png`, animations: 'disabled' })
  await page.setViewportSize({ width: 1440, height: 900 })

  await page.getByTestId('delete-confirm').click()
  await expect(page.getByRole('status')).toContainText(`${NAME} är borttaget.`)
  await expect(page.getByTestId(`list-row-${slug}`)).toHaveCount(0)
  await page.reload()
  await expect(page.getByTestId('list-row-brf-lonnen')).toBeVisible()
  await expect(page.getByTestId(`list-row-${slug}`)).toHaveCount(0)
  expect((await page.request.get('/api/projects')).ok()).toBe(true)
  expect((await (await page.request.get('/api/projects')).json()).map((p: { id: string }) => p.id)).not.toContain(slug)
  for (const url of [`/api/projects/${slug}`, `/b/${slug}/manifest.json`, `/api/projects/${slug}/state`]) {
    expect((await page.request.get(url)).status(), url).toBe(404)
  }
  expect(await changesOf(page, slug)).toEqual([])

  await other.getByTestId('missing-open').click()
  await other.getByLabel('Vad saknas?').fill('Skickat efter borttagningen')
  await other.getByRole('button', { name: 'Spara' }).click()
  await expect.poll(async () => (await stored(other, 'estim:sync')).outbox.length).toBe(0)
  await expect(other.getByTestId('save-status')).not.toContainText('Inte sparat')
  expect(await changesOf(page, slug)).toEqual([])
  await other.close()
  expect((await page.request.delete(`/api/projects/${slug}`, { headers: { Origin: new URL(page.url()).origin } })).status()).toBe(404)
})

test('a project that was not uploaded in the app has no delete button, and the server keeps it', async ({ page }) => {
  await page.goto('/projekt')
  for (const slug of ['brf-lonnen', 'kv-asken', 'kv-linden']) {
    await expect(page.getByTestId(`list-row-${slug}`)).toBeVisible()
    await expect(page.getByTestId(`delete-${slug}`)).toHaveCount(0)
  }
  const refused = await page.request.delete('/api/projects/brf-lonnen', { headers: { Origin: new URL(page.url()).origin } })
  expect([refused.status(), await refused.json()]).toEqual([403, { error: 'brf-lonnen was not uploaded in the app, so it is not removed' }])
  expect((await page.request.get('/b/brf-lonnen/manifest.json')).status()).toBe(200)
})

test('a wrong name removes nothing', async ({ page }) => {
  const slug = await drop(page)
  await expect(page.getByTestId('ov-total')).toBeVisible({ timeout: 30_000 })
  await askToRemove(page, slug)
  for (const wrong of ['Brf Lönne', 'brf lönnen', slug, `${NAME}x`]) {
    await page.getByTestId('delete-name').fill(wrong)
    await expect(page.getByTestId('delete-confirm')).toBeDisabled()
    await page.getByTestId('delete-name').press('Enter')
  }
  await page.getByRole('button', { name: 'Avbryt' }).click()
  await expect(page.getByTestId('delete-dialog')).toHaveCount(0)
  await expect(page.getByTestId(`list-row-${slug}`)).toBeVisible()
  expect((await page.request.get(`/api/projects/${slug}`)).status()).toBe(200)
  expect((await page.request.get(`/b/${slug}/manifest.json`)).status()).toBe(200)

  await askToRemove(page, slug)
  await page.getByTestId('delete-name').fill(` ${NAME} `)
  await page.getByTestId('delete-name').press('Enter')
  await expect(page.getByTestId(`list-row-${slug}`)).toHaveCount(0)
})

test('a project being read is not removed, and the screen says to cancel the reading first', async ({ page }) => {
  await standin({ hold: ['frame'] })
  const slug = await drop(page)
  await expect(page.getByTestId('reading-now')).toHaveText('Lägger upp kalkylens poster', { timeout: 20_000 })
  await askToRemove(page, slug)
  await page.getByTestId('delete-name').fill(NAME)
  await page.getByTestId('delete-confirm').click()
  await expect(page.getByTestId('delete-why')).toHaveText('Projektet läses just nu. Avbryt läsningen först, sedan kan du ta bort det.')
  await page.getByRole('button', { name: 'Avbryt' }).click()
  await expect(page.getByTestId(`list-row-${slug}`)).toContainText('Läses')

  await page.getByTestId(`list-row-${slug}`).click()
  await page.getByTestId('reading-cancel').click()
  await expect(page.getByTestId('reading-now')).toHaveText('Läsningen är avbruten')
  await askToRemove(page, slug)
  await page.getByTestId('delete-name').fill(NAME)
  await page.getByTestId('delete-confirm').click()
  await expect(page.getByTestId(`list-row-${slug}`)).toHaveCount(0)
  expect((await page.request.get(`/api/projects/${slug}/runs/x`)).status()).toBe(404)
})

test('a delete the server fails or does not answer says so, keeps the project, and works once the fault is gone', async ({ page }) => {
  const slug = await drop(page)
  await expect(page.getByTestId('ov-total')).toBeVisible({ timeout: 30_000 })
  const url = `**/api/projects/${slug}`
  for (const fault of ['500', 'no answer']) {
    await page.route(url, (r) => r.request().method() !== 'DELETE' ? r.continue()
      : fault === '500' ? r.fulfill({ status: 500, contentType: 'application/json', body: '{"error": "disk full"}' }) : r.abort())
    await askToRemove(page, slug)
    await page.getByTestId('delete-name').fill(NAME)
    await page.getByTestId('delete-confirm').click()
    await expect(page.getByTestId('delete-why'), fault).toHaveText('Det gick inte att ta bort projektet. Försök igen.')
    await expect(page.getByTestId('delete-dialog')).toBeVisible()
    await expect(page.getByText('är borttaget')).toHaveCount(0)
    await page.unroute(url)

    await page.reload()
    await expect(page.getByTestId(`list-row-${slug}`), fault).toBeVisible()
    await page.getByTestId(`list-row-${slug}`).click()
    await expect(page.getByTestId('ov-total'), fault).toBeVisible()
  }

  await askToRemove(page, slug)
  await page.getByTestId('delete-name').fill(NAME)
  await page.getByTestId('delete-confirm').click()
  await expect(page.getByRole('status').filter({ hasText: 'är borttaget' })).toHaveText(`${NAME} är borttaget.`)
  await expect(page.getByTestId(`list-row-${slug}`)).toHaveCount(0)
  expect((await page.request.get(`/api/projects/${slug}`)).status()).toBe(404)
})
