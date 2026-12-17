// A result opens on Översikt with a card on how to read it: a click opens the tender's page, what each mark on a
// quantity means, where to start. Closed once, it stays closed in this browser. The run in runs/brf-lonnen is invented.
import { test, expect } from '@playwright/test'

const P = '/p/brf-lonnen'

test('Översikt says how to read a result until it is closed, and stays closed in this browser', async ({ page }) => {
  await page.goto(`${P}/oversikt`)
  const card = page.getByRole('region', { name: 'Så läser du resultatet' })
  await expect(card).toContainText('Klicka på en post med källa eller ett leveranskrav, så visas sidan i underlaget som raden kommer från.')
  for (const mark of ['Mängd angiven', 'Mängd räknad', 'Mängd antagen', 'Mängd okänd']) await expect(card.getByText(mark, { exact: true }), mark).toBeVisible()
  await card.getByRole('button', { name: 'Leveranskrav' }).click()
  await expect(page).toHaveURL(new RegExp(`${P}/krav$`))

  await page.goto(`${P}/oversikt`)
  await card.getByRole('button', { name: 'Dölj' }).click()
  await expect(card).toHaveCount(0)
  await page.reload()
  await expect(page.getByTestId('ov-total')).toBeVisible()
  await expect(card).toHaveCount(0)
  await page.goto('/p/kv-asken/oversikt')
  await expect(page.getByTestId('ov-total')).toBeVisible()
  await expect(card).toHaveCount(0)
})

test('with site data blocked, Översikt shows the card and the result, and the card stays closed until the page loads again', async ({ page }) => {
  await page.addInitScript(() => Object.defineProperty(window, 'localStorage', { get() { throw new DOMException('blocked', 'SecurityError') } }))
  await page.goto(`${P}/oversikt`)
  await expect(page.getByTestId('ov-total')).toBeVisible()
  const card = page.getByRole('region', { name: 'Så läser du resultatet' })
  await expect(card).toBeVisible()
  await card.getByRole('button', { name: 'Dölj' }).click()
  await expect(card).toHaveCount(0)
  await expect(page.getByTestId('ov-total')).toBeVisible()
  const menu = page.getByRole('navigation', { name: 'Huvudmeny' })
  await menu.getByText('Moment', { exact: true }).click()
  await expect(page.getByTestId('mo-total')).toBeVisible()
  await menu.getByText('Översikt', { exact: true }).click()
  await expect(page.getByTestId('ov-total')).toBeVisible()
  await expect(card).toHaveCount(0)
})
