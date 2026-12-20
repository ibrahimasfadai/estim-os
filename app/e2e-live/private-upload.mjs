// The local API accepts each part, then the tab loses the second response.
import { readFileSync } from 'node:fs'
import { chromium, expect } from '@playwright/test'

const { baseURL, cookie, a, b } = JSON.parse(readFileSync(0, 'utf8'))
const browser = await chromium.launch()
try {
  const page = await browser.newPage({ baseURL })
  await page.context().addCookies([{ name: 'estim_session', value: cookie, url: baseURL, httpOnly: true }])
  await page.goto('/nytt')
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
  await pick.setInputFiles(files[0])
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
  await expect(page.getByRole('alert')).toContainText('tomma')
  await expect(again).toHaveCount(0)
  expect(writes).toEqual([])
  const create = '**/api/firms/*/uploads'
  for (const [status, reason] of [[400, 'filnamn'], [413, 'för stort'], [410, 'gått ut'], [503, 'avbröts']]) {
    await page.route(create, route => route.fulfill({ status }), { times: 1 })
    await pick.setInputFiles(files)
    await expect(page.getByRole('alert')).toContainText(reason)
    await expect(again).toHaveCount(status === 503 ? 1 : 0)
  }
  await again.click()
  await expect(page.getByRole('heading', { name: /A\.pdf · [0-9a-f]{8}$/ })).toBeVisible()
  await expect(page.getByRole('alert')).toBeVisible()
  expect(sent).toEqual([files[0].buffer.length, 4 << 20])
  await page.getByRole('button', { name: 'Tillbaka till uppladdningar' }).click()
  await expect(page.getByRole('button', { name: 'Fortsätt' })).toBeVisible()
  await page.reload()
  await page.getByRole('button', { name: 'Fortsätt' }).click()
  await pick.setInputFiles([files[0], { ...files[1], buffer: Buffer.alloc(files[1].buffer.length, 6) }])
  await expect(page.getByRole('alert')).toContainText('samma filer')
  await pick.setInputFiles(files)
  await expect(page.getByText('Filerna är mottagna och väntar på kontroll.')).toBeVisible()
  expect(sent).toEqual([files[0].buffer.length, 4 << 20, 3])
  await page.getByRole('button', { name: 'Nytt underlag' }).click()
  await firm.selectOption(b)
  await page.route(create, route => route.fulfill({ status: 403 }), { times: 1 })
  await pick.setInputFiles(files)
  await expect(page.getByRole('alert')).toContainText('behörighet')
  await expect(again).toHaveCount(0)
  const stored = await page.evaluate(() => JSON.stringify([localStorage, sessionStorage]))
  for (const f of files) expect(stored).not.toContain(f.name)
} finally {
  await browser.close()
}
