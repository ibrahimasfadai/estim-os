// Sök (map §20) from the header on every screen and ⌘K, and the list's own search (map §3). The run in
// runs/brf-lonnen is invented: "laddbox" is in post names, on page 1 of D1 and in the flag F2 that two pages disagree.
import { test, expect } from '@playwright/test'

const P = '/p/brf-lonnen'

test('Sök finds a word in the posts, the tender text and the questions, and a hit opens its page in Underlag in a Träff box', async ({ page }) => {
  await page.goto(`${P}/oversikt`)
  await expect(page.getByTestId('ov-total')).toBeVisible()
  await page.keyboard.press('Control+k')
  const dialog = page.getByRole('dialog', { name: 'Sök i underlaget' })
  const input = dialog.getByTestId('search-input')
  await input.fill('zzqx')
  await expect(dialog.getByTestId('search-summary')).toHaveText('Inga träffar. Prova ett annat ord.')

  await input.fill('laddbox')
  await expect(dialog.getByTestId('search-summary')).toHaveText(/^"laddbox" finns på 1 sida i underlaget\. /)
  for (const group of ['Poster i kalkylen', /^I underlaget · \d+ träffar$/, 'Frågor och risker']) await expect(dialog.getByText(group)).toBeVisible()
  await expect(dialog.getByText('Option: en sjunde laddbox', { exact: true })).toBeVisible()
  await expect(dialog.getByText('Effekt per laddbox: 11 kW mot 22 kW')).toBeVisible()

  // Escape closes and the search stays as typed; Enter opens the first line hit
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  await page.getByTestId('search-btn').click()
  await expect(input).toHaveValue('laddbox')
  await expect(dialog.getByText('Frågor och risker')).toBeVisible()
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(new RegExp(`${P}/underlag\\?doc=D1&page=1$`))
  await expect(page.getByTestId('ul-view').locator('[data-focus="true"]', { hasText: 'Träff' }).first()).toBeVisible()
  // the pill leads back to where Sök was opened
  await page.getByRole('button', { name: 'Tillbaka till Översikt' }).click()
  await expect(page).toHaveURL(new RegExp(`${P}/oversikt$`))
})

test('a result with no words of its own offers no Prova row', async ({ page }) => {
  // runs/brf-lonnen has search.suggest [], as every reading's result has
  await page.goto(`${P}/oversikt`)
  await page.getByTestId('search-btn').click()
  const dialog = page.getByRole('dialog', { name: 'Sök i underlaget' })
  const input = dialog.getByTestId('search-input')
  await input.fill('laddbox')
  await expect(dialog.getByText('Poster i kalkylen')).toBeVisible()
  await input.fill('')
  await expect(dialog.getByText('Prova')).toHaveCount(0)
  await expect(dialog.getByRole('button', { name: 'laddbox', exact: true })).toHaveCount(0)
})

test('Sök opens by ⌘K from the first frame that shows it, on a screen with nothing to search, and a word finds nothing there', async ({ page }) => {
  // the key comes in the same task that first puts Sök on the page, before any later effect could listen
  await page.addInitScript(() => new MutationObserver((_, seen) => {
    if (!document.querySelector('[data-testid="search-btn"]')) return
    seen.disconnect()
    dispatchEvent(new KeyboardEvent('keydown', { key: 'k', ctrlKey: true }))
  }).observe(document, { childList: true, subtree: true }))
  await page.route('**/api/projects', (route) => route.fulfill({ json: [] }))
  await page.goto('/projekt')
  const dialog = page.getByRole('dialog', { name: 'Sök i underlaget' })
  await dialog.getByTestId('search-input').fill('kabel')
  await expect(dialog.getByTestId('search-summary')).toHaveText('Inga träffar. Prova ett annat ord.')
  await expect(dialog).toHaveCount(1)
})

test('Sök says in one plain line when the project could not be fetched, and tries again on request', async ({ page }) => {
  await page.route('**/api/projects/brf-lonnen', (route) => route.fulfill({ status: 500 }))
  await page.goto(`${P}/oversikt`)
  await page.getByTestId('search-btn').click()
  const dialog = page.getByRole('dialog', { name: 'Sök i underlaget' })
  await expect(dialog.getByTestId('search-failed')).toHaveText('Kalkylen kunde inte hämtas. Försök igen')
  await expect(dialog.getByTestId('search-summary')).toHaveCount(0)
  await page.unroute('**/api/projects/brf-lonnen')
  await dialog.getByRole('button', { name: 'Försök igen' }).click()
  await dialog.getByTestId('search-input').fill('laddbox')
  await expect(dialog.getByText('Poster i kalkylen')).toBeVisible()
})

test('a lines file that cannot be loaded fails the search, and a second try reads it', async ({ page }) => {
  await page.route('**/b/brf-lonnen/lines/D1.json', (route) => route.fulfill({ status: 500 }))
  await page.goto(`${P}/oversikt`)
  await page.getByTestId('search-btn').click()
  const dialog = page.getByRole('dialog', { name: 'Sök i underlaget' })
  await expect(dialog.getByTestId('search-failed')).toHaveText('Kalkylen kunde inte hämtas. Försök igen')
  await page.unroute('**/b/brf-lonnen/lines/D1.json')
  await dialog.getByRole('button', { name: 'Försök igen' }).click()
  await dialog.getByTestId('search-input').fill('laddbox')
  await expect(dialog.getByText(/^I underlaget · \d+ träffar$/)).toBeVisible()
})

test('the list finds a project by its name and says so when nothing matches', async ({ page }) => {
  await page.goto('/projekt')
  const rows = page.locator('[data-testid^="list-row-"]')
  await expect(rows.first()).toBeVisible()
  expect(await rows.count()).toBeGreaterThan(1)
  await expect(page.getByTestId('search-btn')).toBeVisible()

  const search = page.getByRole('textbox', { name: 'Sök projekt eller kund' })
  await search.fill('lönnen')
  await expect(page.getByTestId('list-row-brf-lonnen')).toBeVisible()
  for (const row of await rows.all()) await expect(row).toContainText(/lönnen/i)

  await search.fill('zzqx')
  await expect(rows).toHaveCount(0)
  await expect(page.getByTestId('list-no-match')).toHaveText('Inget matchar sökningen. Rensa sökningen')
  await page.getByRole('button', { name: 'Rensa sökningen' }).click()
  await expect(search).toHaveValue('')
  await expect(page.getByTestId('list-row-brf-lonnen')).toBeVisible()
})
