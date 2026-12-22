// A quote from a spreadsheet opens on the row of its cell. The run in runs/kv-asken is invented: D1 is a workbook of one
// sheet that intake drew as a page of its rows, each cell as its address and its text. Posts 1.1 to 1.3 quote the text
// of cells B3 to B5. ROW is where intake drew each of those cells, [x, y, w, h] in percent of the page, from
// b/lines/D1.json.
import { test, expect } from '@playwright/test'

const P = '/p/kv-asken'
const ROWS = {
  '1.1': { cell: [15.01, 12, 20.063, 1.6] },
  '1.2': { cell: [15.01, 14, 17.325, 1.6] },
  '1.3': { cell: [15.01, 16, 26.672, 1.6] },
}

for (const [nr, { cell }] of Object.entries(ROWS)) {
  test(`post ${nr}: the quote from a spreadsheet cell is highlighted on that cell's row`, async ({ page }) => {
    await page.goto(`${P}/moment`)
    await page.getByTestId(`post-${nr}`).click()
    const panel = page.getByTestId('kallpanel')
    const sheet = panel.getByLabel('Mängdförteckning el, sida 1')
    await expect(sheet).toBeVisible()
    await expect(panel.getByTestId('source-note')).toHaveCount(0)
    const focus = panel.getByTestId('source-page').locator('[data-focus="true"]')
    await expect(focus).toHaveCount(1)
    // the box in percent of the page lies on the cell's row and inside the cell, after its address
    await expect.poll(async () => {
      // a box not laid out yet has no bounding box, and the poll asks again
      const s = await sheet.boundingBox(), f = await focus.boundingBox()
      if (!s || !f) return false
      const [x0, y0] = [(f.x - s.x) / s.width * 100, (f.y - s.y) / s.height * 100]
      const [x1, y1] = [x0 + f.width / s.width * 100, y0 + f.height / s.height * 100]
      const [cx, cy, cw, ch] = cell
      return x0 > cx && x1 <= cx + cw + 1 && Math.abs(y0 - cy) < 0.5 && Math.abs(y1 - (cy + ch)) < 0.5
    }).toBe(true)
  })
}

test('Underlag counts the spreadsheet as a list that was read, not as pages', async ({ page }) => {
  await page.goto(`${P}/underlag`)
  const sheet = page.getByTestId('ul-doc-D1')
  await expect(sheet).toContainText('Lista')
  await expect(sheet).not.toContainText('sida')
  await expect(sheet).toContainText('Allt medräknat')
  await expect(page.locator('#ul-unread')).toHaveCount(0)
})
