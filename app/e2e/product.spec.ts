// An estimator's way through the product, on the real API, database, worker and live reader: log in, upload the
// invented tender in tests/tender, wait while it is read, open the estimate, see a post's source, fill in what the
// tender does not say and download the calculation. Only Google and its model are stand-ins (./dev).
import { test } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { download, drawn, expect, logIn, picture, send, TENDER, type } from './product'

test('an estimator logs in, uploads a tender, waits, opens the estimate, sees a source and downloads the calculation', async ({ page }) => {
  await page.goto('/logga-in')
  await picture(page, 'login')
  await logIn(page)
  await expect(page.getByTestId('me')).toHaveText('estimator@example.test')

  await page.goto('/nytt')
  await send(page)
  // The card of a reading that runs, then the same card once the worker has published the estimate.
  await expect(page.getByTestId('reading-card').getByRole('button', { name: 'Stoppa läsningen' })).toBeVisible()
  await picture(page, 'waiting')
  await page.getByRole('link', { name: 'Öppna kalkylen' }).click({ timeout: 30_000 })

  await page.getByTestId('ptab-moment').click()
  await expect(page.getByTestId('post-1.1')).toContainText('12 st × 0,5 h = 6 h')
  await page.getByTestId('post-1.1').click()
  // The source shows the page the worker kept, with a box on the line the quantity is quoted from.
  const panel = page.getByTestId('kallpanel')
  const source = panel.getByTestId('source-page')
  await expect(source.locator('[data-focus="true"]')).toBeInViewport()
  await drawn(source)
  await picture(page, 'source')

  // The tender does not say how many fans there are. The calculation is not downloaded until the estimator has.
  await page.getByTestId('export-btn').click()
  await expect(page.getByTestId('export-xlsx')).toHaveCount(0)
  await page.getByTestId('export-open').click()
  await expect(page).toHaveURL(/\/komplettera/)
  const missing = page.getByTestId('komp-3.1').getByRole('textbox')
  await expect(missing).toBeVisible()
  await picture(page, 'komplettera')
  await missing.fill('2')
  await missing.press('Enter')
  await expect(missing).toHaveCount(0)

  // A quantity typed right before the download is in the file: its save goes on only once "Ladda ner" waits for it.
  await page.getByTestId('ptab-moment').click()
  await page.getByTestId('post-1.1').click()
  await page.route('**/review/correct', async (r) => {
    await expect(page.getByTestId('export-xlsx')).toBeDisabled()
    await r.continue()
  })
  await type(page, '1.1', '14')
  await page.getByTestId('export-btn').click()
  const file = await download(page, 'export-xlsx')
  expect(file.suggestedFilename()).toBe(`${TENDER}.xlsx`)
  await expect(page.getByTestId('export-xlsx')).toHaveText('Nedladdad')
  const list = await download(page, 'export-csv')
  expect(list.suggestedFilename()).toBe(`${TENDER}.csv`)
  expect(readFileSync(await list.path(), 'utf8')).toMatch(/Installationskabel.*240/)
  await picture(page, 'export')
  const last = "import json, sys, openpyxl; print(json.dumps(list(openpyxl.load_workbook(open(sys.argv[1], 'rb'))['Kalkyl'].values)[-1]))"
  const total = JSON.parse(execFileSync(fileURLToPath(new URL('../../.venv/bin/python', import.meta.url)), ['-c', last, await file.path()], { encoding: 'utf8' }))
  expect([total[0], total[5]]).toEqual(['Totalt', 32.5]) // 27.5 h read, 2 × 2 h filled in and 2 × 0.5 h added
})
