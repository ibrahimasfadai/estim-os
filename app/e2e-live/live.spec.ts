// What the invented run in runs/brf-lonnen must show, one of each hard case, and that an estimator's edit is stored by
// the backend, not only in the browser. The rules for any result are in walk.spec.ts.
import { test, expect } from '@playwright/test'
import { API } from './env'

const P = '/p/brf-lonnen'

test('the brand is Estim, the tabs are there and the Excel download is all that is left of Integration', async ({ page }) => {
  await page.goto(`${P}/oversikt`)
  const menu = page.getByRole('navigation', { name: 'Huvudmeny' })
  await expect(menu.getByRole('img', { name: 'Estim' })).toBeVisible()
  await expect(menu.getByText('Leveranskrav', { exact: true })).toBeVisible()
  await page.getByTestId('export-btn').click()
  const dialog = page.getByRole('dialog', { name: 'Ladda ner' })
  const file = page.waitForEvent('download')
  await dialog.getByTestId('export-xlsx').click()
  expect((await file).suggestedFilename()).toMatch(/\.xlsx$/)
})

test('each post states where its quantity comes from and whether it has a source', async ({ page }) => {
  await page.goto(`${P}/moment`)
  await expect(page.getByTestId('post-1.1')).toContainText('Mängd angiven')
  await expect(page.getByTestId('post-1.1')).toContainText('Beskr.')
  await expect(page.getByTestId('post-1.2')).toContainText('Mängd antagen')
  await expect(page.getByTestId('post-1.2')).toContainText('Ingen källa, egen bedömning')
  await expect(page.getByTestId('post-1.2').getByTitle('Mängden är en bedömning, den står inte i underlaget')).toBeVisible()
  await expect(page.getByTestId('post-1.3')).toContainText('Mängd antagen')
  await expect(page.getByTestId('post-1.3')).toContainText('Beskr.')
  await expect(page.getByTestId('post-1.3')).not.toContainText('Ingen källa')
  await expect(page.getByTestId('post-1.4')).toContainText('Mängd okänd')
  await expect(page.getByTestId('post-1.4')).toContainText('Okänd st')
  await expect(page.getByTestId('post-1.4')).not.toContainText(' h')

  await page.getByTestId('post-1.2').click()
  await expect(page.getByTestId('kallpanel')).toContainText('Ingen källa, egen bedömning')

  await page.goto(`${P}/oversikt`)
  await expect(page.getByRole('heading', { name: 'Antagna mängder' })).toBeVisible()
})

test('a requirement says "Utan post" only when no post is linked', async ({ page }) => {
  await page.goto(`${P}/krav`)
  await expect(page.getByTestId('krav-flt-utan')).toHaveText('Utan post i kalkylen2')
  await expect(page.getByTestId('krav-flt-fraga')).toHaveText('Fråga till beställaren1')
  await expect(page.getByTestId('krav-flt-kalkyl')).toHaveText('Kopplade1')
  await page.getByTestId('krav-flt-all').click()
  await expect(page.getByTestId('krav-K1')).toContainText('Kopplad')
  await expect(page.getByTestId('krav-K2')).toContainText('Fråga till beställaren')
  await expect(page.getByTestId('krav-K2')).toContainText('1.3 Lastbalansering')
  await expect(page.getByTestId('krav-K3')).toContainText('Utan post')
  await expect(page.getByTestId('krav-K4')).toContainText('Utan post')
  await page.getByTestId('krav-K2').click()
  await expect(page.getByTestId('kallpanel')).toContainText('Fråga till beställaren')
  await expect(page.getByTestId('kallpanel')).toContainText('Lastbalansering')

  await page.goto(`${P}/oversikt`)
  const time = page.getByRole('region', { name: 'Tid, underlag och utskick' })
  await expect(time.getByText('Leveranskrav utan post').locator('..')).toContainText('2')
  const read = page.getByRole('region', { name: 'Underlaget' })
  await expect(read).toContainText('2utan post, kan påverka priset')
  await expect(read).toContainText('1med fråga till beställaren')
  await expect(read).toContainText('1kopplade till kalkylen')
})

test('Översikt counts the pages read and the file that was not read', async ({ page }) => {
  await page.goto(`${P}/oversikt`)
  const read = page.getByRole('region', { name: 'Underlaget' })
  await expect(read).toContainText(/1\s*sida läst/) // the number and its unit are apart by a margin, not a space
  await expect(read).toContainText('1 sida utan text')
  await expect(read.getByRole('button', { name: '1 fil inte läst (DWG)' })).toBeVisible()
  await read.getByRole('button', { name: '1 fil inte läst (DWG)' }).click()
  await expect(page).toHaveURL(new RegExp(`${P}/underlag$`))
  await expect(page.locator('#ul-unread')).toContainText('DWG')
})

test('every hours total names the post it leaves out', async ({ page }) => {
  const note = 'utan 1 post med okänd mängd'
  await page.goto(`${P}/oversikt`)
  const hours = page.getByRole('region', { name: 'Timmar' })
  await expect(hours.getByTestId('ov-total')).toHaveText('25h')
  await expect(hours).toContainText('64 % av timmarna bygger på antagna mängder')
  await expect(hours).toContainText(note)
  const time = page.getByRole('region', { name: 'Tid, underlag och utskick' })
  await expect(time).toContainText('25 h')
  await expect(time).toContainText(note)
  await expect(page.getByTestId('save-status')).not.toContainText('Sparat')

  await page.goto(`${P}/moment`)
  await expect(page.getByTestId('mo-total')).toContainText('25 h')
  await expect(page.getByTestId('mo-total')).toContainText(note)

  await page.goto('/projekt')
  await expect(page.getByTestId('list-row-brf-lonnen')).toContainText('25 h')
  await expect(page.getByTestId('list-row-brf-lonnen')).toContainText(note)
})

// Last: it stores a change, and every test before it reads the run as it came from the pipeline.
test('an edit is in /api/changes and survives cleared browser storage', async ({ browser }) => {
  const first = await browser.newContext()
  const page = await first.newPage()
  await page.goto('/')
  await expect(page.getByText('Brf Lönnen – Laddplatser').first()).toBeVisible()

  await page.goto(`${P}/moment`)
  await page.locator('#who').fill('Testare')
  await page.locator('#who').press('Enter')
  await expect(page.getByTestId('mo-total')).toContainText('25 h')
  await expect(page.getByTestId('save-status')).not.toContainText('Sparat')
  await page.getByTestId('post-1.1').click()
  await page.getByTestId('time-1.1').fill('2')
  await page.getByTestId('time-1.1').press('Enter')
  await expect(page.getByTestId('mo-total')).toContainText('28 h')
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
  await again.goto(`${P}/moment`)
  await expect(again.getByTestId('mo-total')).toContainText('28 h')
  await expect(again.getByTestId('post-1.1')).toContainText('6 st × 2 h = 12 h')
  await fresh.close()
})
