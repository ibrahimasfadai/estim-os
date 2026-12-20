// Only the model answers and login are stand-ins. The ordinary reader checks the uploaded documents,
// publishes its own preview, calculates the hours and locates the blank price field.
import { test, expect } from '@playwright/test'
import ExcelJS from 'exceljs'
import { readFileSync } from 'node:fs'
import { GATEWAY } from './env'

const standin = (what: object) => fetch(`${GATEWAY}/standin`, { method: 'POST', body: JSON.stringify(what) })
const quote = '6 st laddboxar monteras på vägg i garaget.'
const requirement = 'Montera laddboxar på väggen i garaget'
const refs = [{ d: 'D1', p: 1, q: quote }]
const label = 'Anbudssumma för laddboxar'
const answer = {
  'list-1': {
    krav: [{ text: requirement, cat: 'arbete', refs }],
    sidor: [1, 2].map((p) => ({ d: 'D1', p, bild: false })),
  },
  'list-2': { krav: [], sidor: [{ d: 'D2', p: 1, bild: false }] },
  // Neither uploaded document names the project. Its bid form must still open.
  frame: {
    sections: [{ k: '1', name: 'Laddplatser' }],
    outline: [{ nr: '1.1', sec: '1', name: 'Laddbox', krav: ['K1'] }],
  },
  'posts-1': { posts: [{ nr: '1.1', sec: '1', name: 'Laddbox', q: 6, unit: 'st', t: 2, lvl: 'B', refs, basis: 'Två timmar per laddbox' }] },
  'docs-1': {
    docs: [{ id: 'D1', name: 'Beskrivning', pages: [] }, { id: 'D2', name: 'Priser', pages: [] }],
    form: [{ section: 'Anbud', label, kind: 'price', unit: 'kr', refs: [{ d: 'D2', p: 1, q: label }], answer: null }],
  },
}

test.afterEach(async () => { await standin({}) })

test('ordinary upload shows a checked quote while another document is being read, then hours and an editable bid', async ({ page }) => {
  const form = new ExcelJS.Workbook()
  form.addWorksheet('Anbud').addRow([label, null, 'kr'])
  await standin({ hold: ['list-2'], answer })
  await page.goto('/nytt')
  const chooser = page.waitForEvent('filechooser')
  await page.getByRole('button', { name: 'Välj filer eller zip' }).click()
  await (await chooser).setFiles([
    { name: 'Beskrivning.pdf', mimeType: 'application/pdf', buffer: readFileSync(new URL('./tender/Brf Lönnen/Beskrivning.pdf', import.meta.url)) },
    { name: 'Priser.xlsx', mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', buffer: Buffer.from(await form.xlsx.writeBuffer()) },
  ])

  const preview = page.getByTestId('requirements-preview')
  await expect(preview).toContainText(requirement, { timeout: 20_000 })
  await expect(preview).toContainText('Läst 2 av 3 sidor')
  await expect(preview).toContainText(quote)
  await expect(page.getByTestId('ov-total')).toHaveCount(0)
  await preview.getByRole('button', { name: 'Beskrivning.pdf · sida 1' }).click()
  const source = preview.getByTestId('source-page')
  await expect(source.locator('[data-focus=true]')).toBeVisible()
  await expect.poll(() => source.locator('img').evaluate((img: HTMLImageElement) => img.naturalWidth)).toBeGreaterThan(0)
  const url = (await source.locator('img').getAttribute('src'))!
  await page.reload()
  await expect(preview).toContainText(quote)
  await expect(preview.locator('input, textarea, [contenteditable]')).toHaveCount(0)

  const name = page.locator('header h1')
  await expect(name).toHaveText('Nytt projekt')
  const slug = page.url().split('/p/')[1].split('/')[0]
  // The result is ready but the first response is lost during handoff.
  await page.route(`**/api/projects/${slug}`, (r) => r.abort(), { times: 1 })
  await standin({ go: true })
  await expect(page.getByTestId('ov-total')).toHaveText('12h', { timeout: 30_000 })
  await expect(name).toHaveText('Nytt projekt')
  await expect(preview).toHaveCount(0)
  expect((await page.request.get(url)).status()).toBe(404)
  const tabs = page.getByRole('navigation', { name: 'Projektets delar' })
  await tabs.getByTestId('ptab-moment').click()
  const post = page.getByTestId('post-1.1')
  await expect(post).toContainText('Mängd angiven')
  await post.click()
  await expect(page.getByTestId('kallpanel').getByTestId('source-quote')).toHaveText(`”${quote}”`)

  await tabs.getByTestId('ptab-anbud').click()
  await expect(page.getByTestId('anbud-doc')).toContainText('NYTT PROJEKT')
  const price = page.getByRole('textbox', { name: label })
  await expect(price).toHaveValue('')
  await page.getByTestId('anbud-doc').getByRole('button', { name: /s\. 1/ }).click()
  await expect(page.getByTestId('kallpanel').getByTestId('source-quote')).toHaveText(`”${label}”`)
  await price.fill('18600')
  await price.blur()
  await expect(page.getByTestId('save-status')).toHaveText('Sparat')
  await page.reload()
  await expect(price).toHaveValue(/^18\s600$/)
  await expect(name).toHaveText('Nytt projekt')
  await expect(page.getByTestId('anbud-doc')).toContainText('NYTT PROJEKT')
})
