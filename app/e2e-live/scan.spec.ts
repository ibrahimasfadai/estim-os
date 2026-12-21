// A quote on a scanned page opens on the quoted words, and says that the page's text is machine-read. The run in
// runs/kv-graniten is invented: D1 is one page of text drawn as a picture with no text layer, so its lines come from
// Tesseract in intake and the manifest lists it under `ocr`; D2 prints its text. Posts 1.1 and 1.2 quote two lines of
// D1, post 1.3 a line of D2. INK is where each quoted phrase is drawn on D1, [x, y, w, h] in percent of the page.
import { test, expect } from '@playwright/test'

const P = '/p/kv-graniten'
const NOTE = 'Sidan är en bild och texten är maskinläst, så ett tecken kan vara fel.'
const QUOTES = {
  '1.1': { q: 'Ny undercentral UC2 monteras i teknikrummet', ink: [9.85, 20.82, 50.97, 1.45] },
  '1.2': { q: 'Befintlig central UC1 demonteras', ink: [9.85, 25.52, 35.97, 1.45] },
}

for (const [nr, { q, ink }] of Object.entries(QUOTES)) {
  test(`post ${nr}: the quote on a scanned page is highlighted on the quoted words and called machine-read`, async ({ page }) => {
    await page.goto(`${P}/moment`)
    await page.getByTestId(`post-${nr}`).click()
    const panel = page.getByTestId('kallpanel')
    await expect(panel.getByTestId('source-quote')).toHaveText(`”${q}”`)
    await expect(panel.getByTestId('source-note')).toHaveText(NOTE)
    const focus = panel.getByTestId('source-page').locator('[data-focus="true"]')
    await expect(focus).toHaveCount(1)
    const sheet = panel.getByLabel('Teknisk beskrivning el, sida 1')
    // the box in percent of the page: it starts on the first word, covers the last, and lies on the line
    await expect.poll(async () => {
      // a box not laid out yet has no bounding box, and the poll asks again
      const s = await sheet.boundingBox(), f = await focus.boundingBox()
      if (!s || !f) return false
      const [x0, y0] = [(f.x - s.x) / s.width * 100, (f.y - s.y) / s.height * 100]
      const [x1, y1] = [x0 + f.width / s.width * 100, y0 + f.height / s.height * 100]
      const [ix, iy, iw, ih] = ink
      return Math.abs(x0 - ix) < 1 && x1 >= ix + iw - 0.5 && x1 - (ix + iw) < 3 && Math.abs(y0 - iy) < 1 &&
        Math.abs(y1 - (iy + ih)) < 1
    }).toBe(true)
  })
}

test('post 1.3: a quote on a page that prints its text is not called machine-read', async ({ page }) => {
  await page.goto(`${P}/moment`)
  await page.getByTestId('post-1.3').click()
  const panel = page.getByTestId('kallpanel')
  await expect(panel.getByTestId('source-quote')).toHaveText('”Nödbelysningsarmaturer monteras i trapphuset”')
  await expect(panel.getByTestId('source-page').locator('[data-focus="true"]')).toHaveCount(1)
  await expect(panel.getByTestId('source-note')).toHaveCount(0)
})

test('Underlag marks the scanned page as machine-read and not the printed one', async ({ page }) => {
  await page.goto(`${P}/underlag`)
  await expect(page.getByTestId('ul-page-D1-1').getByTestId('ul-page-note')).toHaveText(NOTE)
  await expect(page.getByTestId('ul-page-D2-1')).toBeVisible()
  await expect(page.getByTestId('ul-page-D2-1').getByTestId('ul-page-note')).toHaveCount(0)
})
