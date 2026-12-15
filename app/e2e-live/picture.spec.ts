// A drawing sheet that is only a picture. The run in runs/kv-pennan is invented: E-20 is one A2 sheet drawn as a
// picture with no text layer, so intake reads it with Tesseract and marks it ocr, and code's label index has no label
// there. Post 1.1, 3 st, quotes the label B1 on it; check marks it assumed.
import { test, expect } from '@playwright/test'

const P = '/p/kv-pennan'

test('on a sheet read from the picture, the line says that code could not count because the sheet\'s text is a picture', async ({ page }) => {
  await page.goto(`${P}/moment`)
  await page.getByTestId('post-1.1').click()
  const panel = page.getByTestId('kallpanel')
  await expect(panel.getByTestId('drawing-sheet')).toHaveText(/^E-20\s*Koden kunde inte räkna, bladets text är en bild$/)
  await expect(panel.getByTestId('drawing-total')).toHaveText('Koden kunde inte räkna · läsningen 3')
  await expect(page.getByTestId('drawn-1.1')).toHaveCount(0)
})

test('Underlag names the file whose drawing is a picture and what to ask the client for', async ({ page }) => {
  await page.goto(`${P}/underlag`)
  const file = page.locator('#ul-pictures').getByTestId('ul-picture-file')
  await expect(file).toHaveText('E-20 Belysning.pdfPDF · 1 sida. 1 ritningssida har texten som bild. Be beställaren om den som PDF med text.')
  await expect(page.locator('#ul-unread')).toHaveCount(0)
})
