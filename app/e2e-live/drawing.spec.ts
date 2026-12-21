// A line counted from a drawing: a mark on every label code counts for it, the sum per sheet, and code's count beside
// the reading's. The run in runs/kv-lyktan is invented: one drawing of three sheets. Post 1.1, 8 st, quotes label A1 on
// sheets 1 (4 printed) and 2 (3 printed); post 1.2, 2 st, quotes A2 (2 printed); post 1.3 quotes only the title of
// sheet 3, whose symbols carry no text. Check marks 1.1 and 1.3 assumed, and flags 1.1 as a conflict.
import { test, expect } from '@playwright/test'

const P = '/p/kv-lyktan'

test('a counted line marks every label on each sheet, with the sum per sheet and code\'s count beside the reading\'s', async ({ page }) => {
  await page.goto(`${P}/moment`)
  await page.getByTestId('post-1.1').click()
  const panel = page.getByTestId('kallpanel')
  const sheets = panel.getByTestId('drawing-sheet')
  await expect(sheets).toHaveText([/^E-10 s\. 1\s*A1 4 = 4$/, /^E-10 s\. 2\s*A1 3 = 3$/])
  await expect(panel.getByTestId('drawing-total')).toHaveText('Koden räknar 7 · läsningen 8')
  const viewer = panel.getByTestId('source-page')
  for (const [i, n] of [[0, 4], [1, 3]] as const) {
    await sheets.nth(i).getByRole('button').click()
    await expect(panel.getByText(new RegExp(`^Sida ${i + 1} av 3`))).toBeVisible()
    await expect(viewer.locator('[data-mark]')).toHaveCount(n)
    // every mark lies inside the part of the viewer you can see
    await expect.poll(() => viewer.evaluate((v) => {
      const c = v.getBoundingClientRect()
      return [...v.querySelectorAll('[data-mark]')].every((m) => {
        const b = m.getBoundingClientRect()
        return b.left >= c.left && b.top >= c.top && b.right <= c.left + v.clientWidth && b.bottom <= c.top + v.clientHeight
      })
    })).toBe(true)
  }
})

test('on a sheet where code finds no label, the line says code could not count', async ({ page }) => {
  await page.goto(`${P}/moment`)
  await page.getByTestId('post-1.3').click()
  const panel = page.getByTestId('kallpanel')
  await expect(panel.getByTestId('drawing-sheet')).toHaveText(/^E-10 s\. 3\s*Koden kunde inte räkna, bladet har inga etiketter som text$/)
  await expect(panel.getByTestId('drawing-total')).toHaveText('Koden kunde inte räkna · läsningen 5')
  await expect(panel.getByText(/^Sida 3 av 3/)).toBeVisible()
  await expect(panel.getByTestId('source-page').locator('[data-mark]')).toHaveCount(0)
})

test('a line where code counts another number shows code\'s number in its row', async ({ page }) => {
  await page.goto(`${P}/moment`)
  await expect(page.getByTestId('drawn-1.1')).toHaveText('ritningen 7')
  await expect(page.getByTestId('drawn-1.2')).toHaveCount(0)
  await expect(page.getByTestId('drawn-1.3')).toHaveCount(0)
})

test('a line where code counts another number is a conflict that names both counts, and no question for the client', async ({ page }) => {
  const title = '1.1 Armatur A1, infälld LED: koden räknar 7, läsningen har 8 st'
  // Översikt lists only what disagrees between documents, and code's count against the reading's is not that
  await page.goto(`${P}/oversikt`)
  await expect(page.getByRole('region', { name: 'Vad estim har läst' })).toBeVisible()
  await expect(page.getByTestId('ov-gap-motstrid')).toHaveCount(0)
  await page.goto(`${P}/underlag`)
  const flag = page.getByTestId('flag-count-1.1')
  await expect(flag).toContainText(title)
  await expect(flag).toContainText('Påverkar 1 post')
  await flag.click()
  await expect(page.getByTestId('kallpanel')).toContainText(title)
  await page.goto(`${P}/anbud`)
  await expect(page.getByText('Läsningen gav inga frågor till beställaren.')).toBeVisible()
  await expect(page.getByText(title)).toHaveCount(0)
})
