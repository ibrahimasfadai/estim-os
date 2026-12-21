// A count taken from a drawing that the tender calls a guide reads "ca", and the tender's line that says so is one
// click away. The run in runs/kv-lyktan is invented: sheet 1 prints the note PLACERINGAR ÄR VÄGLEDANDE, and its
// b/guides.json names the count of A2 on that sheet, row n1 of the counts table, and post 1.2, which rests on it, with
// that note. Post 1.1 rests on no such count. Post 1.2 stays counted: the mark is code's, "ca" is beside it.
import { test, expect } from '@playwright/test'

const P = '/p/kv-lyktan'
const NOTE = 'PLACERINGAR ÄR VÄGLEDANDE'

test('a line that rests on a count from a guide drawing reads "ca", with the tender\'s line one click away', async ({ page }) => {
  await page.goto(`${P}/moment`)
  const row = page.getByTestId('post-1.2')
  await expect(row).toContainText('ca 2 st')
  await expect(row).toContainText('Mängd räknad')
  await expect(page.getByTestId('post-1.1').getByTestId('guide')).toHaveCount(0)
  await row.getByTestId('guide').click()
  const panel = page.getByTestId('kallpanel')
  await expect(panel.getByText('Vägledande ritning')).toBeVisible()
  await expect(panel.getByTestId('guide-why')).toHaveText(new RegExp(`^”${NOTE}”\\s*E-10 s\\. 1$`))
  await expect(panel.getByText(/^Sida 1 av 3/)).toBeVisible()
  await expect(panel.getByText(NOTE).last()).toBeVisible()
})

test('the count itself reads "ca" in the counts table, with the tender\'s line one click away', async ({ page }) => {
  await page.goto(`${P}/mangder`)
  const row = page.getByTestId('ma-row-counts-n1')
  await expect(row).toContainText('ca 2')
  await expect(row).toContainText('Räknat ur ritning')
  await row.getByTestId('guide').click()
  const panel = page.getByTestId('kallpanel')
  await expect(panel.getByTestId('guide-why')).toHaveText(new RegExp(`^”${NOTE}”\\s*E-10 s\\. 1$`))
  await expect(panel.getByText(/^Sida 1 av 3/)).toBeVisible()
})
