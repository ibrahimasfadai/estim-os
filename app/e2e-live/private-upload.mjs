// The local API accepts each part, then the tab loses the second response.
import { readFileSync } from 'node:fs'
import { chromium, expect } from '@playwright/test'

const { baseURL, cookie } = JSON.parse(readFileSync(0, 'utf8'))
const browser = await chromium.launch()
try {
  const page = await browser.newPage({ baseURL })
  await page.context().addCookies([{ name: 'estim_session', value: cookie, url: baseURL, httpOnly: true }])
  await page.goto('/nytt')
  const files = [
    { name: 'A.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.7 synthetic') },
    { name: 'B.pdf', mimeType: 'application/pdf', buffer: Buffer.alloc((4 << 20) + 3, 5) },
  ]
  const sent = []
  await page.route('**/upload', async route => {
    if (route.request().method() !== 'PUT') return route.continue()
    sent.push(route.request().postDataBuffer().length)
    const response = await route.fetch()
    expect(response.status()).toBe(204)
    if (sent.length === 2) await route.abort()
    else await route.fulfill({ response })
  })
  const pick = page.getByTestId('drop-files')
  await expect(pick).toHaveCount(1)
  await pick.setInputFiles(files)
  await expect(page.getByRole('alert')).toBeVisible()
  expect(sent).toEqual([files[0].buffer.length, 4 << 20])
  await page.reload()
  await page.getByRole('button', { name: 'Fortsätt' }).click()
  await pick.setInputFiles([files[0], { ...files[1], buffer: Buffer.alloc(files[1].buffer.length, 6) }])
  await expect(page.getByRole('alert')).toContainText('samma filer')
  await pick.setInputFiles(files)
  await expect(page.getByText('Filerna är kontrollerade och sparade.')).toBeVisible()
  expect(sent).toEqual([files[0].buffer.length, 4 << 20, 3])
  const stored = await page.evaluate(() => JSON.stringify([localStorage, sessionStorage]))
  for (const f of files) expect(stored).not.toContain(f.name)
} finally {
  await browser.close()
}
