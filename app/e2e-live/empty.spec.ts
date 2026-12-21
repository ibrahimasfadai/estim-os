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
  // the two blank pages are in no el document, so Översikt counts them with the scanned pages, not as not concerning el
  await expect(page.getByRole('region', { name: 'Vad estim har läst' })).toContainText('2skannade, behöver granskas')

  await page.goto(`/p/${slug}/underlag`)
  await expect(page.locator('#ul-empty').getByTestId('ul-empty-file')).toHaveText('Baksida.pdfPDF · 1 sida. Ingen text hittades på 1 sida')
  await expect(page.locator('#ul-unread')).toHaveCount(0)
  for (const at of ['D1-1', 'D2-2']) {
    await expect(page.getByTestId(`ul-page-${at}`)).toContainText('Ingen text på sidan')
    await expect(page.getByTestId(`ul-page-${at}`).getByTestId('ul-page-note')).toHaveText('Sidan är en bild, och maskinläsningen hittade ingen text på den.')
  }
  await expect(page.getByTestId('ul-page-D2-1').getByTestId('ul-page-note')).toHaveText('Sidan är en bild och texten är maskinläst, så ett tecken kan vara fel.')
})
