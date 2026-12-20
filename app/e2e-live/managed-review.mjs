import { readFileSync } from 'node:fs'
import { chromium, expect } from '@playwright/test'

const { baseURL, accounts, slug, note, proof, output } = JSON.parse(readFileSync(0, 'utf8'))
const browser = await chromium.launch()
const issues = []
async function login(account, viewport, existing) {
  const context = existing ?? await browser.newContext({ baseURL, viewport, serviceWorkers: 'block' })
  if (!existing) await context.route('**/*', route => {
    const url = new URL(route.request().url())
    if (url.origin === baseURL || url.protocol === 'blob:') return route.continue()
    issues.push(url.origin)
    return route.abort()
  })
  const page = await context.newPage()
  page.on('pageerror', e => issues.push(e.message))
  await page.goto('/logga-in')
  await page.getByLabel('E-post', { exact: true }).fill(account + '@example.test')
  await page.getByLabel('Lösenord', { exact: true }).fill(accounts[account])
  await page.getByRole('button', { name: 'Logga in' }).click()
  await expect(page.getByRole('button', { name: 'Logga ut' })).toBeVisible()
  return page
}

const review = p => p.getByTestId('managed-review')
const first = p => p.getByTestId('post-1.1')
const button = (p, name) => p.getByRole('button', { name })
async function open(page) {
  await page.goto('/projekt')
  await page.getByTestId('list-row-' + slug).click()
  await page.getByRole('link', { name: 'Granska kalkylen' }).click()
  await expect(review(page)).toContainText(note)
}
async function inspect(page, name) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  if (proof) await page.screenshot({ path: proof + '/' + name + '.png', fullPage: true })
}
try {
  for (const [width, height, count] of [[1366, 880, 4], [390, 844, 7]]) {
    const size = { width, height }
    const owner = await login('owner', size)
    const editor = await login('editor', size)
    await open(owner)
    await open(editor)
    const src = editor.waitForResponse(r => r.url().includes('/review/page?') && r.status() === 200)
    await button(first(editor), /sida 2/).click()
    const sourceURL = (await src).url()
    const viewer = first(editor).getByTestId('source-viewer')
    await expect(viewer.locator('[data-focus="true"]')).toBeVisible()
    await expect.poll(() => viewer.locator('img').evaluateAll(imgs => imgs.some(i => i.complete && i.naturalWidth))).toBe(true)
    await expect(viewer).toContainText("300 %")
    await expect(viewer.locator('[data-focus="true"]')).toBeInViewport()
    await inspect(editor, width + '-source')
    await button(first(editor), /sida 2/).click()
    await button(first(editor), 'Ändra mängd').click()
    await first(editor).getByLabel('Ny mängd').fill(String(count))
    await inspect(editor, width + '-edit')
    await button(first(editor), 'Spara').click()
    const total = (count * 2 + 4) + ' h'
    await expect(editor.getByTestId('review-hours')).toHaveText(total)
    await expect(first(editor)).toContainText('Inköp · Uttag · ' + count + ' st')
    await expect(button(editor, /Godkänn|Exportera/)).toHaveCount(0)
    await review(editor).getByRole('link', { name: 'Inköpslista' }).click()
    await expect(review(editor)).toContainText(count + ' st')
    await button(owner, count === 4 ? /Godkänn/ : /Exportera/).click()
    await expect(owner.getByRole('alert')).toContainText('Läs in aktuell version')
    await button(owner, 'Läs in igen').click()
    await expect(owner.getByTestId('review-hours')).toHaveText(total)
    await button(owner, /Godkänn version/).click()
    await expect(button(owner, 'Exportera Excel')).toBeVisible()
    await editor.reload()
    await expect(button(editor, 'Exportera Excel')).toBeVisible()
    await review(editor).getByRole('link', { name: 'Historik' }).click()
    await expect(review(editor)).toContainText('editor@example.test')
    await expect(review(editor)).toContainText('owner@example.test')
    await inspect(editor, width + '-audit')
    const downloaded = editor.waitForEvent('download')
    await button(editor, 'Exportera Excel').click()
    await (await downloaded).saveAs(output + '/' + count + '.xlsx')
    const fresh = await login('viewer', size)
    await open(fresh)
    await expect(fresh.getByTestId('review-hours')).toHaveText(total)
    await expect(button(fresh, /Ändra mängd|Exportera|Godkänn/)).toHaveCount(0)
    await inspect(fresh, width + '-viewer')
    await button(first(fresh), /sida 2/).click()
    await expect(fresh.getByTestId('source-viewer')).toBeVisible()
    const switched = await login('stranger', size, fresh.context())
    await fresh.evaluate(() => window.dispatchEvent(new Event('focus')))
    await expect(review(fresh)).toHaveCount(0)
    await expect(fresh.getByRole('heading', { name: 'Logga in' })).toBeVisible()
    const { session } = await (await switched.request.get('/api/me')).json()
    expect((await switched.request.get(sourceURL, { headers: { 'X-Estim-Session': session } })).status()).toBe(403)
    await expect(switched.getByTestId('list-row-' + slug)).toHaveCount(0)
    for (const page of [owner, editor, fresh]) await page.context().close()
    console.log(width, 'source, edit, stale request, approval, reopened Excel, viewer and account switch passed')
  }
  expect(issues).toEqual([])
} finally {
  await browser.close()
}
