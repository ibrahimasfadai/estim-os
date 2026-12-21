// Underlag's one-file view (reference design §9 "One file", §7.5): a page opened from the Källpanel or from a page link on
// Leveranskrav lands on that file and page with its item's box dark, and the pill above it leads back. The run in
// runs/brf-lonnen is invented: one description of two pages, whose first page every post and requirement quotes.
import { test, expect } from '@playwright/test'

const P = '/p/brf-lonnen'

test('Öppna i Underlag opens the page with the post dark, and the pill leads back to the post and the search', async ({ page }) => {
  await page.goto(`${P}/moment`)
  await page.getByTestId('mo-search').fill('Last')
  await page.getByTestId('post-1.3').click()
  const panel = page.getByTestId('kallpanel')
  await expect(panel.getByLabel('Beskrivning, sida 1')).toBeVisible()
  await panel.getByRole('button', { name: 'Öppna i Underlag' }).click()

  await expect(page).toHaveURL(/\/underlag\?doc=D1&page=1&sel=p%3A1\.3$/)
  await expect(panel).toHaveCount(0)
  const file = page.getByTestId('ul-view')
  await expect(file).toContainText('Sida 1 av 2')
  await expect(file.locator('[data-focus="true"]', { hasText: '1.3' }).first()).toBeVisible()
  await expect(page.getByRole('complementary', { name: 'Sidan' })).toContainText('1.3Lastbalansering')
  const pill = page.getByRole('button', { name: 'Tillbaka till Moment · 1.3 Lastbalansering' })
  await pill.click()

  await expect(page).toHaveURL(/\/moment\?sel=p%3A1\.3$/)
  await expect(panel).toContainText('Post 1.3')
  await expect(pill).toHaveCount(0)
  await expect(page.getByTestId('mo-search')).toHaveValue('Last')

  // the viewer's icon opens the same page
  await panel.getByRole('button', { name: 'Öppna hela sidan i Underlag' }).click()
  await expect(page).toHaveURL(/\/underlag\?doc=D1&page=1&sel=p%3A1\.3$/)
  await expect(pill).toBeVisible()

  // a visit by the tab starts with no search, so a post linked from elsewhere is in the list
  const tabs = page.getByRole('navigation', { name: 'Projektets delar' })
  await tabs.getByTestId('ptab-krav').click()
  await tabs.getByTestId('ptab-moment').click()
  await expect(page.getByTestId('mo-search')).toHaveValue('')
})

test('a page link on Leveranskrav opens its page with the requirement as a hit, and the pill returns to the filter and the scroll', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 480 })
  await page.goto(`${P}/krav`)
  await page.getByTestId('krav-flt-all').click()
  // a closed Källpanel is not offered on Underlag, which shows its pages itself
  await page.getByTestId('krav-K3').click()
  await page.getByRole('button', { name: 'Dölj källpanelen' }).click()
  const link = page.getByTestId('krav-K3').getByRole('button', { name: 'Beskr. s. 1' })
  await link.scrollIntoViewIfNeeded()
  const y = await page.evaluate(() => window.scrollY)
  expect(y).toBeGreaterThan(0)
  await link.click()

  await expect(page).toHaveURL(/\/underlag\?doc=D1&page=1&sel=k%3AK3$/)
  const file = page.getByTestId('ul-view')
  await expect(file.locator('[data-focus="true"]')).toHaveCount(1)
  await expect(file.locator('[data-focus="true"]')).toHaveText('Träff')
  // the requirement's first 46 characters name it
  await expect(page.getByRole('button', { name: 'Tillbaka till Leveranskrav · Laddplatserna skyltas enligt beställarens anvi…' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Visa källpanel' })).toHaveCount(0)

  // a box on the page picks its item, and the way back stays
  await file.getByRole('button', { name: 'Belysning i garaget', exact: true }).click()
  await expect(page).toHaveURL(/sel=p%3A1\.4$/)
  await expect(file.locator('[data-focus="true"]', { hasText: '1.4' }).first()).toBeVisible()
  await page.getByRole('button', { name: /^Tillbaka till Leveranskrav/ }).click()
  await expect(page).toHaveURL(/\/krav\?sel=k%3AK3$/)
  await expect(page.getByTestId('krav-flt-all')).toHaveAttribute('aria-pressed', 'true')
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(y)
})

test('a row of Underlag opens its file in Underlag, and Allt underlag and the browser\'s Back return to the list', async ({ page }) => {
  await page.goto(`${P}/underlag`)
  await page.getByTestId('ul-doc-D1').click()
  await expect(page).toHaveURL(/\/underlag\?doc=D1&page=1$/)
  await page.goBack()
  await expect(page.getByTestId('ul-page-D1-1')).toBeVisible()
  await page.goForward()
  await expect(page.getByTestId('ul-view')).toContainText('Den här sidan: Gav poster')
  await expect(page.getByTestId('kallpanel')).toHaveCount(0)
  await expect(page.getByRole('button', { name: /^Tillbaka till/ })).toHaveCount(0)
  await page.getByLabel('Nästa sida').click()
  await expect(page).toHaveURL(/page=2$/)
  await expect(page.getByTestId('ul-view')).toContainText('Sida 2 av 2')
  await page.getByLabel('Fil').selectOption({ label: 'Allt underlag · 2 filer' })
  await expect(page).toHaveURL(/\/underlag$/)
  await expect(page.getByTestId('ul-page-D1-1')).toBeVisible()
})
