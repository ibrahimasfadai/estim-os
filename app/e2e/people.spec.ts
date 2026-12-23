// Two people on one tender: who may open it, change it and download it.
import { type Browser, type Page } from '@playwright/test'
import { download, expect, google, logIn, open, PASSWORD, picture, READ, read, TENDER, test, type } from './product'

/** The estimator's request as an administrator sends it. No screen invites or assigns yet. */
async function ask(page: Page, path: string, data: object) {
  const me = await (await page.request.get('/api/me')).json()
  const r = await page.request.post(path.replace('<firm>', me.firms[0].id), {
    data, headers: { Origin: new URL(page.url()).origin, 'X-Estim-Session': me.session },
  })
  expect(r.ok(), path).toBe(true)
  return r
}

/** A colleague who joins the firm by the link in their invitation, on a browser of their own. */
async function colleague(page: Page, browser: Browser, email: string) {
  const { localId: uid } = await google({ add: { email, password: crypto.randomUUID(), emailVerified: true } })
  const { invitation } = await (await ask(page, '/api/firms/<firm>/members', { email })).json()
  const theirs = await (await browser.newContext({ baseURL: new URL(page.url()).origin })).newPage()
  await theirs.goto(`/logga-in#invitation=${invitation}`)
  // the account has no password they know: the page sends an email, whose link sets one
  await theirs.getByLabel('E-post', { exact: true }).fill(email)
  await theirs.getByRole('button', { name: 'Välj lösenord' }).click()
  await expect(theirs.getByTestId('sign-note')).toHaveText(`Mejlet är skickat till ${email}.`)
  await google({ follow: { email, password: PASSWORD } })
  await logIn(theirs, email)
  await expect(theirs.getByTestId('me')).toHaveText(email)
  return { theirs, uid }
}

test('a colleague opens the tender only once they are on it, and one who may only look changes and downloads nothing', async ({ page, browser }) => {
  await page.goto('/projekt')
  const { theirs, uid } = await colleague(page, browser, 'kollega@example.test')
  await theirs.goto(`${READ}/oversikt`)
  await expect(theirs).toHaveURL('/projekt')
  await expect(theirs.getByText('Inga förfrågningar här ännu.')).toBeVisible()
  await expect(theirs.getByTestId('toast')).toContainText('Du har inte åtkomst till projektet.')
  await ask(page, `/api${READ.replace('/p/', '/projects/')}/members`, { uid, role: 'viewer' })
  await open(theirs, `${READ}/moment?sel=p:1.1`)
  await expect(theirs.getByTestId('kallpanel').getByTestId('qty-1.1')).toHaveText('12')
  await expect(theirs.getByTestId('kallpanel').getByRole('textbox')).toHaveCount(0)
  await expect(theirs.getByTestId('status-pill')).toHaveText('Räknas')
  await expect(theirs.getByRole('button', { name: 'Ändra status' })).toHaveCount(0)
  await expect(theirs.getByTestId('export-btn')).toHaveCount(0)
  await picture(theirs, 'viewer')
  await theirs.goto('/projekt')
  await expect(theirs.getByTestId(/^list-row-/)).toHaveCount(1)
  await expect(theirs.getByTestId(/^delete-/)).toHaveCount(0)
})

test('two estimators on one tender: the first change stands, and a colleague downloads what the owner approved and nothing later', async ({ page, browser }) => {
  const project = await read(page)
  const { theirs, uid } = await colleague(page, browser, 'kalkylator@example.test')
  await ask(page, `/api${project.replace('/p/', '/projects/')}/members`, { uid, role: 'editor' })
  await open(theirs, `${project}/moment?sel=p:1.1`)
  await page.goto(`${project}/moment?sel=p:1.1`)
  await expect(page.getByTestId('qty-1.1')).toHaveValue('12')
  await type(theirs, '1.1', '14')
  await expect(theirs.getByTestId('changed-1.1')).toHaveText('Ändrad av dig')
  await type(page, '1.1', '10')
  await expect(page.getByTestId('toast')).toContainText('Post 1.1 är inte sparad.')
  await expect(page.getByTestId('qty-1.1')).toHaveValue('14')
  await expect(page.getByTestId('kallpanel').getByText('Satt av en kollega').first()).toBeVisible()
  await expect(page.getByTestId('changed-1.1')).toHaveCount(0)
  await picture(page, 'colleague')

  // the owner fills in what is missing, and their download approves the calculation
  const offered = async (on: Page) => {
    await on.goto(`${project}/oversikt`)
    await on.getByTestId('export-btn').click()
    await expect(on.getByTestId('export-dialog')).toBeVisible()
    return on.getByTestId('export-xlsx')
  }
  await page.goto(`${project}/moment?sel=p:3.1`)
  await type(page, '3.1', '2')
  await expect(page.getByTestId('changed-3.1')).toBeVisible()
  await expect(await offered(theirs)).toHaveCount(0)
  await offered(page)
  await download(page, 'export-xlsx')
  await offered(theirs)
  expect((await download(theirs, 'export-xlsx')).suggestedFilename()).toBe(`${TENDER}.xlsx`)
  await page.goto(`${project}/moment?sel=p:1.1`)
  await type(page, '1.1', '13')
  await expect(page.getByTestId('changed-1.1')).toBeVisible()
  await expect(await offered(theirs)).toHaveCount(0)
})
