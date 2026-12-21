// Chromium against the disposable private API, with only invented accounts and documents.
import { readFileSync } from 'node:fs'
import { chromium, expect } from '@playwright/test'

const { baseURL, cookie, a, b, tender, cancelled } = JSON.parse(readFileSync(0, 'utf8'))
const browser = await chromium.launch()
try {
  const context = await browser.newContext({ baseURL })
  await context.addCookies([{ name: 'estim_session', value: cookie, url: baseURL, httpOnly: true }])
  const page = await context.newPage()
  await page.goto('/nytt')
  if (tender) {
    await cancelSaved(page)
    await submitSaved(page)
  } else await sendFiles(page)
} finally {
  await browser.close()
}

async function sendFiles(page) {
  const firm = page.getByLabel('Företag')
  const writes = []
  page.on('request', req => { if (['PUT', 'POST'].includes(req.method())) writes.push(req.method()) })
  for (const change of ['firm', 'navigate', 'remount']) {
    await firm.selectOption(a)
    await page.getByTestId('drop-zone').evaluate(zone => {
      const file = new File(['private'], 'old.pdf')
      window.scanned = false
      file.slice = () => { window.scanned = true; return new Blob(['private']) }
      const entry = { isFile: true, fullPath: '/old/old.pdf', file: ok => ok(file) }
      const folder = { isDirectory: true, createReader: () => ({ readEntries(ok) {
        window.finishScan = () => ok([entry])
        this.readEntries = done => done([])
      } }) }
      const event = new Event('drop', { bubbles: true })
      const items = [{ kind: 'file', webkitGetAsEntry: () => folder }]
      zone.dispatchEvent(Object.assign(event, { dataTransfer: { items, types: ['Files'] } }))
    })
    if (change === 'navigate') {
      // Resolve in the navigation click's own task, before React commits the new screen.
      const path = await page.getByTestId('nav-projekt').evaluate(button => {
        button.click()
        window.finishScan()
        return location.pathname
      })
      expect(path).toBe('/projekt')
      await expect(firm).toHaveCount(0)
      await page.getByTestId('nav-new').click()
    } else {
      if (change === 'firm') await firm.selectOption(b)
      else {
        await page.getByTestId('nav-projekt').click()
        await expect(firm).toHaveCount(0)
        await page.getByTestId('nav-new').click()
        await firm.selectOption(a)
      }
      await page.evaluate(() => window.finishScan())
    }
    expect(await page.evaluate(() => window.scanned)).toBe(false)
  }
  const files = [
    { name: 'A.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.7 synthetic') },
    { name: 'B.pdf', mimeType: 'application/pdf', buffer: Buffer.alloc((4 << 20) + 3, 5) },
  ]
  // A hash already in progress can also finish between navigation and unmount.
  await page.evaluate(() => {
    const digest = crypto.subtle.digest.bind(crypto.subtle)
    crypto.subtle.digest = async (...args) => {
      const result = await digest(...args)
      crypto.subtle.digest = digest
      document.querySelector('[data-testid="nav-projekt"]').click()
      return result
    }
  })
  const pick = page.getByTestId('drop-files')
  const send = page.getByRole('button', { name: 'Skicka för läsning' })
  await pick.setInputFiles(files[0])
  await expect(page.getByText('A.pdf', { exact: true })).toBeVisible()
  expect(writes).toEqual([])
  await send.click()
  await expect(firm).toHaveCount(0)
  await page.getByTestId('nav-new').click()
  await firm.selectOption(b)
  expect(writes).toEqual([])
  const sent = []
  await page.route('**/upload', async route => {
    if (route.request().method() !== 'PUT') return route.continue()
    sent.push(route.request().postDataBuffer().length)
    const response = await route.fetch()
    expect(response.status()).toBe(204)
    if (sent.length === 2) await route.abort()
    else await route.fulfill({ response })
  })
  await expect(pick).toHaveCount(1)
  const again = page.getByRole('button', { name: 'Försök igen' })
  await pick.setInputFiles({ ...files[0], name: '.hidden.pdf' })
  await expect(page.getByRole('alert')).toContainText('Inga filer')
  await pick.setInputFiles({ ...files[0], buffer: Buffer.alloc(0) })
  await send.click()
  await expect(page.getByRole('alert')).toContainText('tomma')
  await expect(again).toHaveCount(0)
  expect(writes).toEqual([])
  const create = '**/api/firms/*/uploads'
  for (const [status, reason] of [[400, 'filnamn'], [413, 'för stort'], [410, 'gått ut'], [503, 'avbröts']]) {
    await page.route(create, route => route.fulfill({ status }), { times: 1 })
    await pick.setInputFiles(files)
    await send.evaluate(button => { button.click(); button.click() })
    await expect(page.getByRole('alert')).toContainText(reason)
    await expect(again).toHaveCount(status === 503 ? 1 : 0)
  }
  expect(writes).toEqual(Array(4).fill('POST'))
  await again.click()
  await expect(page.getByRole('heading', { name: /A\.pdf · [0-9a-f]{8}$/ })).toBeVisible()
  await expect(page.getByRole('alert')).toBeVisible()
  expect(sent).toEqual([files[0].buffer.length, 4 << 20])
  await page.getByRole('button', { name: 'Tillbaka till uppladdningar' }).click()
  await expect(page.getByRole('button', { name: 'Fortsätt' })).toBeVisible()
  await page.reload()
  await page.getByRole('button', { name: 'Fortsätt' }).click()
  await expect(page.getByText('Välj samma mapp eller filer igen.', { exact: false })).toBeVisible()
  await expect(send).toHaveCount(0)
  await pick.setInputFiles([files[0], { ...files[1], buffer: Buffer.alloc(files[1].buffer.length, 6) }])
  await send.click()
  await expect(page.getByRole('alert')).toContainText('samma filer')
  await pick.setInputFiles(files)
  await send.click()
  await expect(page.getByText('Filkontrollen står i kö')).toBeVisible()
  expect(sent).toEqual([files[0].buffer.length, 4 << 20, 3])
  await page.getByTestId('nav-new').click()
  await firm.selectOption(b)
  await page.route(create, route => route.fulfill({ status: 403 }), { times: 1 })
  await pick.setInputFiles(files)
  await send.click()
  await expect(page.getByRole('alert')).toContainText('behörighet')
  await expect(again).toHaveCount(0)
  const stored = await page.evaluate(() => JSON.stringify([localStorage, sessionStorage]))
  for (const f of files) expect(stored).not.toContain(f.name)
}

// Click in the same task as the fresh response, before the next write or React's cleanup.
async function interrupt(button) {
  await button.evaluate(button => {
    const json = Response.prototype.json
    Response.prototype.json = async function () {
      const body = await json.call(this)
      if (this.url.endsWith('/upload/resume')) {
        Response.prototype.json = json
        button.click()
      }
      return body
    }
  })
}

async function cancelSaved(page) {
  const other = await page.context().newPage()
  await other.goto('/nytt')
  const seals = []
  for (const tab of [page, other]) {
    tab.on('request', req => { if (req.url().endsWith('/seal')) seals.push(req.url()) })
    const row = tab.locator('.glass').filter({ hasText: cancelled.slice(0, 8) })
    await row.getByRole('button', { name: 'Fortsätt' }).click()
    await expect(tab.getByRole('button', { name: 'Skicka för läsning' })).toBeVisible()
  }
  await interrupt(page.getByRole('button', { name: 'Avbryt uppladdningen' }))
  await page.getByRole('button', { name: 'Skicka för läsning' }).click()
  await expect(page.getByRole('button', { name: 'Fortsätt' })).toHaveCount(1)
  await other.getByRole('button', { name: 'Skicka för läsning' }).click()
  await expect(other.getByRole('alert')).toContainText('behörighet')
  await other.close()
  expect(seals).toEqual([])
}

// The previous computer lost the last storage receipt. This browser has only a fresh login.
async function submitSaved(page) {
  const writes = []
  page.on('request', req => {
    if (['PUT', 'POST'].includes(req.method())) writes.push([req.method(), new URL(req.url()).pathname])
  })
  const upload = `/api/projects/${tender}/upload`
  const open = page.getByRole('button', { name: 'Fortsätt' })
  const send = page.getByRole('button', { name: 'Skicka för läsning' })
  await open.click()
  await expect(page.getByRole('status')).toContainText('Alla filer är sparade')
  for (const text of ['2 filer', 'folder/0.pdf', 'folder/1.pdf'])
    await expect(page.getByText(text, { exact: true })).toBeVisible()
  await expect(send).toBeVisible()
  await expect(page.getByTestId('drop-zone')).toHaveCount(0)
  expect(writes).toEqual([['POST', upload + '/resume']])
  await page.getByRole('button', { name: 'Tillbaka till uppladdningar' }).click()
  await open.click()
  await expect(send).toBeVisible()
  expect(writes).toEqual(Array(2).fill(['POST', upload + '/resume']))

  // The confirmation rechecks access. A stale tab must leave without submitting.
  await page.route('**/upload/resume', route => route.continue({
    headers: { ...route.request().headers(), 'x-estim-session': 'old' },
  }), { times: 1 })
  await send.click()
  await expect(page).toHaveURL(baseURL + '/logga-in')
  await page.goto('/nytt')
  await open.click()
  await expect(send).toBeVisible()

  await interrupt(page.getByTestId('nav-projekt'))
  await send.click()
  await expect(page).toHaveURL(baseURL + '/projekt')
  await page.getByTestId('nav-new').click()
  await open.click()
  await expect(send).toBeVisible()
  expect(writes.every(([method, path]) => method === 'POST' && path === upload + '/resume')).toBe(true)

  // The job exists even if the submitting computer never receives the receipt.
  await page.route('**/upload/seal', async route => {
    expect((await route.fetch()).status()).toBe(202)
    await route.abort()
  })
  await send.evaluate(button => { button.click(); button.click() })
  await expect(page).toHaveURL(baseURL + `/p/${tender}/oversikt`)
  await expect(page.getByText('Filkontrollen står i kö')).toBeVisible()
  await expect(page.getByTestId(`nav-project-${tender}`)).toContainText('Filkontroll i kö')
  await expect(page).toHaveTitle('Filkontroll i kö · Private tender')
  await expect(send).toHaveCount(0)
  expect(writes.filter(([, path]) => !path.endsWith('/resume'))).toEqual([['POST', upload + '/seal']])
  const stored = await page.evaluate(() => JSON.stringify([localStorage, sessionStorage]))
  expect(stored).not.toContain('folder/')
  expect(stored).not.toContain(tender)
}
