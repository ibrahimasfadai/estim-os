// Logging in and out, and what a person without a session sees.
import { test } from '@playwright/test'
import { EMAIL, expect, google, logIn, picture, READ } from './product'

test('a wrong password, a blocked account, too many tries, a silent log-in service and a used invitation each say so, and the right password logs in', async ({ page }) => {
  const note = page.getByTestId('sign-note')
  await page.goto('/logga-in#invitation=anvand')
  await logIn(page)
  await expect(note).toHaveText('Inbjudan gick inte att använda.')
  await page.getByRole('button', { name: 'Fortsätt utan inbjudan' }).click()
  await logIn(page, EMAIL, 'fel-losenord')
  await expect(note).toHaveText('Fel e-post eller lösenord.')
  await picture(page, 'login-refused')
  for (const [said, undone, line] of [
    [{ outage: true }, { outage: false }, 'Det gick inte att logga in. Försök igen.'],
    [{ block: EMAIL }, { unblock: EMAIL }, 'Kontot saknar åtkomst.'],
    [{ refuse: 'TOO_MANY_ATTEMPTS_TRY_LATER' }, { refuse: null }, 'För många försök. Vänta 15 minuter.'],
  ] as const) {
    await google(said)
    try {
      await logIn(page)
      await expect(note).toHaveText(line)
    } finally {
      await google(undone)
    }
  }
  // the email that sets a password goes out three times, and then waits as well
  await page.getByRole('button', { name: 'Välj lösenord' }).click()
  for (let n = 0; n < 3; n++) await page.getByRole('button', { name: 'Skicka igen' }).click()
  await expect(note).toHaveText('För många försök. Vänta 15 minuter.')
  await logIn(page)
  await expect(page.getByTestId('me')).toHaveText(EMAIL)
})

test('a project\'s address asks for the log-in and leads back to it, and nothing of the project is left after the log-out', async ({ page }) => {
  await page.goto(`${READ}/krav`)
  await logIn(page)
  await expect(page).toHaveURL(`${READ}/krav`)
  await expect(page.getByTestId('reading-summary')).toBeVisible()   // a new browser shows it first, once
  await page.reload()
  const rows = page.getByTestId(/^krav-K\d+$/)
  await expect(rows.first()).toBeVisible()

  // the server does not say who is logged in: one line, and a way to try again
  await page.route('**/api/me', (r) => r.fulfill({ status: 503 }))
  await page.reload()
  await expect(page.getByText('Sidan kunde inte öppnas.')).toBeVisible()
  await page.unroute('**/api/me')
  await page.getByRole('button', { name: 'Försök igen' }).click()
  await expect(rows.first()).toBeVisible()

  // a log-out the server does not take is told: the person must not walk away logged in
  await page.route('**/api/logout', (r) => r.fulfill({ status: 503 }))
  await page.getByTestId('log-out').click()
  await expect(page.getByTestId('toast')).toContainText('Du är fortfarande inloggad.')
  await page.unroute('**/api/logout')
  await page.getByTestId('log-out').click()
  await expect(page).toHaveURL('/logga-in')
  await page.goBack()
  await expect(page).toHaveURL(/\/logga-in\?till=/)
  await expect(rows).toHaveCount(0)
})

test('the app\'s own files, which anyone gets without logging in, hold no project', async ({ request }) => {
  const files = new Set(['/'])
  for (const file of files) {
    const text = await (await request.get(file)).text()
    // a result in a script would come with the time it was read
    expect(text, file).not.toMatch(/addedAt["']?:\s*["'`]\d{4}-/)
    for (const [name] of text.matchAll(/[\w.-]+-[\w-]{8}\.js/g)) files.add(`/assets/${name}`)
  }
  expect(files.size).toBeGreaterThan(2)   // the page, its script and the one that writes Excel files
})
