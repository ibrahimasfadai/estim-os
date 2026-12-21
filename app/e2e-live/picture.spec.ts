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

test('Underlag counts the sheet read from the picture as scanned, though a post quotes it', async ({ page }) => {
  await page.goto(`${P}/underlag`)
  const sheet = page.getByTestId('ul-doc-D1')
  await expect(sheet).toContainText('1 post')
  await expect(sheet).toContainText('1 sida skannad, svårläst')
  await expect(page.getByRole('complementary', { name: 'Sidan' })).toContainText('Skannad, svårläst1')
  await expect(page.locator('#ul-unread')).toHaveCount(0)
})
