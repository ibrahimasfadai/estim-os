// Before every spec: the invented account sets its password from the owner's link, which logs it in, and its session
// is kept in out/state.json for the specs to start from. The password is made here and kept nowhere.
import { test as setup, expect } from '@playwright/test'
import { SESSION, addAccount } from './account'
import { EMAIL, NAME } from './env'

setup('the invented account sets its password from the owner\'s link and is logged in', async ({ page }) => {
  const password = crypto.randomUUID()
  await page.goto(addAccount(EMAIL, NAME))
  await page.getByLabel('Nytt lösenord', { exact: true }).fill(password)
  await page.getByLabel('Samma lösenord igen', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Spara och logga in' }).click()
  await expect(page.getByTestId('me')).toHaveText(NAME)
  await page.evaluate(() => localStorage.clear())
  await page.context().storageState({ path: SESSION })
})
