// A scanned page with nothing on it, read by the real API and pipeline with the stand-in AI gateway (tests/standin.py),
// which answers every step with nothing, so the result holds what code read. The tender in tender/Kv Sländan is
// invented: Baksida.pdf is the blank back of a scanned sheet, and Beskrivning.pdf a page of text drawn as a picture
// with no text layer, then the blank back of that sheet.
import { test, expect } from '@playwright/test'
import { fileURLToPath } from 'node:url'
import { GATEWAY } from './env'

const TENDER = fileURLToPath(new URL('./tender/Kv Sländan', import.meta.url))
const standin = (what: object) => fetch(`${GATEWAY}/standin`, { method: 'POST', body: JSON.stringify(what) })

test.afterEach(async () => { await standin({}) })

test('a scanned page with nothing on it is read as a page without text, its file is named, and the rest is read', async ({ page }) => {
  await standin({ hold: ['frame'] })
  await page.goto('/nytt')
  await page.getByTestId('drop-input').setInputFiles(TENDER)
  await expect(page).toHaveURL(/\/p\/kv-slandan[^/]*\/oversikt$/)
  const slug = /\/p\/([^/]+)\//.exec(page.url())![1]
  const rows = page.getByTestId('file-check').getByTestId('file-row')
  await expect(rows).toHaveText(['Baksida.pdfPDF · 1 sida. Ingen text hittades på 1 sida', 'Beskrivning.pdfPDF · 2 sidor. Ingen text hittades på 1 sida'], { timeout: 20_000 })

  await standin({ go: true })
  await expect(page.getByTestId('ov-total')).toBeVisible({ timeout: 30_000 })
  // every page of both files was read from its picture, so Översikt counts all three with the scanned pages, as Underlag does
  await expect(page.getByRole('region', { name: 'Vad estim har läst' })).toContainText('3skannade, behöver granskas')

  // every page of both files was read from its picture, the blank ones too
  await page.goto(`/p/${slug}/underlag`)
  await expect(page.getByTestId('ul-doc-D1')).toContainText('1 sida skannad, svårläst')
  await expect(page.getByTestId('ul-doc-D2')).toContainText('2 sidor skannade, svårlästa')
  await expect(page.locator('#ul-unread')).toHaveCount(0)
  await expect(page.getByRole('complementary', { name: 'Sidan' })).toContainText('Skannad, svårläst3')
})
