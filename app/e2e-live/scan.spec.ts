// A quote on a scanned page opens on the quoted words. The run in runs/kv-graniten is invented: one page of text drawn
// as a picture with no text layer, so its lines come from Tesseract in intake. Posts 1.1 and 1.2 quote two of its
// lines. INK is where each quoted phrase is drawn, [x, y, w, h] in percent of the page.
import { test, expect } from '@playwright/test'

const P = '/p/kv-graniten'
const QUOTES = {
  '1.1': { q: 'Ny undercentral UC2 monteras i teknikrummet', ink: [9.85, 20.82, 50.97, 1.45] },
  '1.2': { q: 'Befintlig central UC1 demonteras', ink: [9.85, 25.52, 35.97, 1.45] },
}

for (const [nr, { q, ink }] of Object.entries(QUOTES)) {
  test(`post ${nr}: the quote on a scanned page is highlighted on the quoted words`, async ({ page }) => {
    await page.goto(`${P}/moment`)
    await page.getByTestId(`post-${nr}`).click()
    const panel = page.getByTestId('kallpanel')
    await expect(panel.getByTestId('source-quote')).toHaveText(`”${q}”`)
    const focus = panel.getByTestId('source-page').locator('[data-focus="true"]')
    await expect(focus).toHaveCount(1)
    const sheet = panel.getByLabel('Teknisk beskrivning el, sida 1')
    // the box in percent of the page: it starts on the first word, covers the last, and lies on the line
    await expect.poll(async () => {
      const s = (await sheet.boundingBox())!, f = (await focus.boundingBox())!
      const [x0, y0] = [(f.x - s.x) / s.width * 100, (f.y - s.y) / s.height * 100]
      const [x1, y1] = [x0 + f.width / s.width * 100, y0 + f.height / s.height * 100]
      const [ix, iy, iw, ih] = ink
      return Math.abs(x0 - ix) < 1 && x1 >= ix + iw - 0.5 && x1 - (ix + iw) < 3 && Math.abs(y0 - iy) < 1 &&
        Math.abs(y1 - (iy + ih)) < 1
    }).toBe(true)
  })
}
