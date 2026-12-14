// Before every spec: the owner adds the invented account in Google's console (the stand-in), it logs in on the log-in
// screen, and its session is kept in out/state.json for the specs to start from. The password is made here and kept
// nowhere.
import { test as setup, expect } from '@playwright/test'
import { SESSION, addAccount } from './account'
import { EMAIL } from './env'

setup('the invented account the owner added in Google\'s console logs in', async ({ page }) => {
  const password = await addAccount(EMAIL)
  await page.goto('/logga-in')
  await page.getByLabel('E-post', { exact: true }).fill(EMAIL)
  await page.getByLabel('Lösenord', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Logga in' }).click()
  await expect(page.getByTestId('me')).toHaveText(EMAIL)
  await page.evaluate(() => localStorage.clear())
  await page.context().storageState({ path: SESSION })
})
