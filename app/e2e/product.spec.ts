// An estimator's way through the product, on the real API, database, worker and live reader: log in, upload the
// invented tender in tests/tender, wait while it is read, open the estimate, see a post's source and download the
// calculation. Only Google and its model are stand-ins (./dev). Each step leaves a picture in out/.
import { test, expect } from '@playwright/test'
import ExcelJS from 'exceljs'
import { fileURLToPath } from 'node:url'

const TENDER = fileURLToPath(new URL('../../tests/tender/Husen', import.meta.url))

test('an estimator logs in, uploads a tender, waits, opens the estimate, sees a source and downloads the calculation', async ({ page }) => {
  const picture = (name: string) => page.screenshot({ path: fileURLToPath(new URL(`./out/${name}.png`, import.meta.url)) })
  await page.goto('/logga-in')
  await page.getByLabel('E-post', { exact: true }).fill('estimator@example.test')
  await page.getByLabel('Lösenord', { exact: true }).fill('lokal-demo-1')
  await picture('1-login')
  await page.getByRole('button', { name: 'Logga in' }).click()
  await expect(page.getByTestId('me')).toHaveText('estimator@example.test')

  await page.goto('/nytt')
  const chooser = page.waitForEvent('filechooser')
  await page.getByRole('button', { name: 'Släpp förfrågningsunderlaget här' }).click()
  await (await chooser).setFiles(TENDER)
  await picture('2-upload')
  await page.getByRole('button', { name: 'Läs underlaget' }).click()

  // The card of a reading that runs, then the same card once the worker has published the estimate.
  await expect(page.getByTestId('reading-card').getByRole('button', { name: 'Stoppa läsningen' })).toBeVisible()
  await picture('3-waiting')
  await page.getByRole('link', { name: 'Öppna kalkylen' }).click({ timeout: 30_000 })

  await page.getByTestId('ptab-moment').click()
  await expect(page.getByTestId('post-2.1')).toContainText('2 st × 2 h = 4 h')
  await picture('4-estimate')
  await page.getByTestId('post-2.1').click()
  // The source shows the page the worker kept, with a box on the line the quantity is quoted from.
  const panel = page.getByTestId('kallpanel')
  await panel.getByRole('button', { name: 'H2', exact: true }).first().click()
  const source = panel.getByTestId('source-page')
  await expect(source.locator('[data-focus="true"]')).toBeInViewport()
  await expect.poll(() => source.locator('img').first().evaluate((i: HTMLImageElement) => i.naturalWidth)).toBeGreaterThan(0)
  await picture('5-source')

  await page.getByTestId('export-btn').click()
  const download = page.waitForEvent('download')
  await page.getByTestId('export-xlsx').click()
  const file = await download
  expect(file.suggestedFilename()).toBe('Husen.xlsx')
  await expect(page.getByTestId('export-xlsx')).toHaveText('Nedladdad')
  await picture('6-export')
  const book = new ExcelJS.Workbook()
  await book.xlsx.readFile(await file.path())
  const total = book.getWorksheet('Kalkyl')!.lastRow!
  expect([total.getCell(1).value, total.getCell(6).value]).toEqual(['Totalt', 6])
})
