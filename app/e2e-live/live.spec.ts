// The standing rules with the backend on: an estimator's edit is stored by the backend, not only in the browser, and
// nothing on screen is false or invented. The run in runs/brf-lonnen is invented and holds one of each hard case.
import { test, expect, type Page } from '@playwright/test'
import { API } from './env'

const P = '/p/brf-lonnen'
/** What each remaining tab shows once its project has loaded. */
const TABS: [string, (p: Page) => ReturnType<Page['getByTestId']>][] = [
  ['oversikt', (p) => p.getByTestId('ov-total')],
  ['underlag', (p) => p.getByTestId('ul-doc-D1')],
  ['krav', (p) => p.getByTestId('krav-flt-all')],
  ['moment', (p) => p.getByTestId('mo-total')],
  ['mangder', (p) => p.getByText('Inga mängder')],
]
const FALSE = ['Inte i underlaget', 'alla sidor är inlästa', 'Klart att skicka', 'Klar att skicka', 'Stadium EL']

async function noFalseText(page: Page, where: string) {
  const text = await page.locator('body').innerText()
  for (const s of FALSE) expect(text, `"${s}" on ${where}`).not.toContain(s)
  await expect(page.locator('img[alt="Stadium EL"]')).toHaveCount(0)
}

test('what pretends is gone, and its routes lead to a page that exists', async ({ page }) => {
  for (const path of ['/', '/koncern', '/nytt', '/nytt/las', '/finns-inte']) {
    await page.goto(path)
    await expect(page, path).toHaveURL(/\/projekt$/)
    await expect(page.getByText('Brf Lönnen – Laddplatser').first()).toBeVisible()
  }
  for (const tab of ['inkop', 'anbud', 'installningar']) {
    await page.goto(`${P}/${tab}`)
    await expect(page, tab).toHaveURL(new RegExp(`${P}/oversikt$`))
    await expect(page.getByTestId('ov-total')).toBeVisible()
  }

  const menu = page.getByRole('navigation', { name: 'Huvudmeny' })
  await expect(menu.getByRole('img', { name: 'Estim' })).toBeVisible()
  for (const t of ['Koncernöversikt', 'Nytt projekt', 'Inköpslista', 'Anbud', 'Inställningar']) await expect(menu.getByText(t, { exact: true }), t).toHaveCount(0)
  await expect(menu.getByText('Leveranskrav', { exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Sök', exact: true })).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Integration' })).toHaveCount(0)
  await expect(page.getByText('Justera')).toHaveCount(0)
  await page.keyboard.press('Control+k')
  await expect(page.getByRole('dialog')).toHaveCount(0)

  // the Excel download is all that is left of Integration
  await page.getByTestId('export-btn').click()
  const dialog = page.getByRole('dialog', { name: 'Ladda ner' })
  await expect(dialog.getByText('Integrationer')).toHaveCount(0)
  await expect(dialog.getByRole('img', { name: 'Symbrio' })).toHaveCount(0)
  const file = page.waitForEvent('download')
  await dialog.getByTestId('export-xlsx').click()
  expect((await file).suggestedFilename()).toMatch(/\.xlsx$/)

  // no way into Inställningar from a post
  await page.goto(`${P}/moment?sel=p:1.1`)
  await expect(page.getByTestId('post-tiden')).toBeVisible()
  await expect(page.getByTestId('kallpanel').getByRole('button', { name: 'Inställningar' })).toHaveCount(0)
})

test('no tab shows a false claim', async ({ page }) => {
  await page.goto('/projekt')
  await expect(page.getByTestId('list-row-brf-lonnen')).toContainText('Under kalkyl')
  await noFalseText(page, '/projekt')
  for (const [tab, ready] of TABS) {
    await page.goto(`${P}/${tab}`)
    await expect(ready(page)).toBeVisible()
    await expect(page.getByText('Under kalkyl').first()).toBeVisible()
    await noFalseText(page, tab)
  }
  // every requirement and every post, open in the Källpanel
  await page.goto(`${P}/krav`)
  await page.getByTestId('krav-flt-all').click()
  for (const k of ['K1', 'K2', 'K3', 'K4']) {
    await page.getByTestId(`krav-${k}`).click()
    await expect(page.getByTestId('kallpanel')).toBeVisible()
    await noFalseText(page, `krav ${k}`)
  }
  await page.goto(`${P}/moment`)
  for (const nr of ['1.1', '1.2', '1.3', '1.4']) {
    await page.getByTestId(`post-${nr}`).click()
    await expect(page.getByTestId('kallpanel')).toContainText(`Post ${nr}`)
    await noFalseText(page, `post ${nr}`)
  }
})

test('each post states where its quantity comes from and whether it has a source', async ({ page }) => {
  await page.goto(`${P}/moment`)
  await expect(page.getByTestId('post-1.1')).toContainText('Mängd angiven')
  await expect(page.getByTestId('post-1.1')).toContainText('Beskr.')
  await expect(page.getByTestId('post-1.2')).toContainText('Mängd antagen')
  await expect(page.getByTestId('post-1.2')).toContainText('Ingen källa, egen bedömning')
  await expect(page.getByTestId('post-1.2').getByTitle('Mängden är en bedömning, den står inte i underlaget')).toBeVisible()
  await expect(page.getByTestId('post-1.3')).toContainText('Mängd antagen')
  await expect(page.getByTestId('post-1.3')).toContainText('Beskr.')
  await expect(page.getByTestId('post-1.3')).not.toContainText('Ingen källa')
  await expect(page.getByTestId('post-1.4')).toContainText('Mängd okänd')
  await expect(page.getByTestId('post-1.4')).toContainText('Okänd st')
  await expect(page.getByTestId('post-1.4')).not.toContainText(' h')

  await page.getByTestId('post-1.2').click()
  await expect(page.getByTestId('kallpanel')).toContainText('Ingen källa, egen bedömning')

  await page.goto(`${P}/oversikt`)
  await expect(page.getByRole('heading', { name: 'Antagna mängder' })).toBeVisible()
})

test('a requirement says "Utan post" only when no post is linked', async ({ page }) => {
  await page.goto(`${P}/krav`)
  await expect(page.getByTestId('krav-flt-utan')).toHaveText('Utan post i kalkylen2')
  await expect(page.getByTestId('krav-flt-fraga')).toHaveText('Fråga till beställaren1')
  await expect(page.getByTestId('krav-flt-kalkyl')).toHaveText('Kopplade1')
  await page.getByTestId('krav-flt-all').click()
  await expect(page.getByTestId('krav-K1')).toContainText('Kopplad')
  await expect(page.getByTestId('krav-K2')).toContainText('Fråga till beställaren')
  await expect(page.getByTestId('krav-K2')).toContainText('1.3 Lastbalansering')
  await expect(page.getByTestId('krav-K3')).toContainText('Utan post')
  await expect(page.getByTestId('krav-K4')).toContainText('Utan post')
  for (const row of await page.locator('[data-testid^="krav-K"]').all()) {
    const t = await row.innerText()
    expect(t.includes('Utan post') && t.includes('Finns i'), t).toBe(false)
  }
  await page.getByTestId('krav-K2').click()
  await expect(page.getByTestId('kallpanel')).toContainText('Fråga till beställaren')
  await expect(page.getByTestId('kallpanel')).toContainText('Lastbalansering')

  await page.goto(`${P}/oversikt`)
  const time = page.getByRole('region', { name: 'Tid, underlag och utskick' })
  await expect(time.getByText('Leveranskrav utan post').locator('..')).toContainText('2')
  const read = page.getByRole('region', { name: 'Underlaget' })
  await expect(read).toContainText('2utan post, kan påverka priset')
  await expect(read).toContainText('1med fråga till beställaren')
  await expect(read).toContainText('1kopplade till kalkylen')
})

test('Översikt counts the pages read and the file that was not read', async ({ page }) => {
  await page.goto(`${P}/oversikt`)
  const read = page.getByRole('region', { name: 'Underlaget' })
  await expect(read).toContainText(/1\s*sida läst/) // the number and its unit are apart by a margin, not a space
  await expect(read).toContainText('1 sida utan text')
  await expect(read.getByRole('button', { name: '1 fil inte läst (DWG)' })).toBeVisible()
  await read.getByRole('button', { name: '1 fil inte läst (DWG)' }).click()
  await expect(page).toHaveURL(new RegExp(`${P}/underlag$`))
  await expect(page.locator('#ul-unread')).toContainText('DWG')
})

test('Underlag lists the unread files, then every page with what it gave', async ({ page }) => {
  await page.goto(`${P}/underlag`)
  const order = page.locator('[data-testid="ul-unread-row"], [data-testid^="ul-doc-"], [data-testid^="ul-page-"]')
  await expect(order.first()).toBeVisible()
  expect(await order.evaluateAll((els) => els.map((e) => (e as HTMLElement).dataset.testid))).toEqual(['ul-unread-row', 'ul-doc-D1', 'ul-page-D1-1', 'ul-page-D1-2'])
  await expect(page.getByTestId('ul-unread-row')).toContainText('DWG')
  const p1 = page.getByTestId('ul-page-D1-1')
  await expect(p1).toContainText('Sex laddplatser i garaget.')
  await expect(p1).toContainText('4 av 6')
  await expect(p1).toContainText('8 citat')
  await expect(p1).toContainText('poster 4 · krav 4')
  await expect(page.getByTestId('ul-page-D1-2')).toContainText('Ingen text på sidan')
  await expect(page.getByTestId('ul-page-D1-2')).toContainText('Inga citat')

  // the requirements no post takes are listed on the page of their quote, and nothing else is
  await expect(p1).toContainText('2 leveranskrav utan post')
  expect(await p1.locator('[data-testid^="ul-open-"]').evaluateAll((els) => els.map((e) => (e as HTMLElement).dataset.testid))).toEqual(['ul-open-K3', 'ul-open-K4'])
  await expect(page.getByRole('complementary', { name: 'Underlaget' })).toContainText('Leveranskrav utan post2')

  // the open requirement opens in the Källpanel with its quote marked
  await p1.getByTestId('ul-open-K3').click()
  const panel = page.getByTestId('kallpanel')
  await expect(panel).toContainText('Laddplatserna skyltas enligt beställarens anvisning.')
  await expect(panel).toContainText('Utan post')
  await expect(panel).toContainText('Sida 1 av 2')
  await expect(panel.locator('[data-box="1"][data-focus="true"]')).toHaveCount(1)
})

test('a requirement set aside says why, and not that another contractor does it', async ({ page }) => {
  await page.goto(`${P}/krav`)
  await page.getByTestId('krav-flt-all').click()
  const k5 = page.getByTestId('krav-K5')
  await expect(k5).toContainText('Inte i kalkylen')
  await expect(k5).not.toContainText('Annan entreprenad')
  await expect(page.getByTestId('krav-why-K5')).toHaveText('Beställaren numrerar platserna själv.')
  await k5.click()
  await expect(page.getByTestId('kallpanel')).toContainText('Beställaren numrerar platserna själv.')
})

test('every hours total names the post it leaves out', async ({ page }) => {
  const note = 'utan 1 post med okänd mängd'
  await page.goto(`${P}/oversikt`)
  const hours = page.getByRole('region', { name: 'Timmar' })
  await expect(hours.getByTestId('ov-total')).toHaveText('25h')
  await expect(hours).toContainText('64 % av timmarna bygger på antagna mängder')
  await expect(hours).toContainText(note)
  const time = page.getByRole('region', { name: 'Tid, underlag och utskick' })
  await expect(time).toContainText('25 h')
  await expect(time).toContainText(note)
  await expect(page.getByTestId('save-status')).not.toContainText('Sparat')

  await page.goto(`${P}/moment`)
  await expect(page.getByTestId('mo-total')).toContainText('25 h')
  await expect(page.getByTestId('mo-total')).toContainText(note)

  await page.goto('/projekt')
  await expect(page.getByTestId('list-row-brf-lonnen')).toContainText('25 h')
  await expect(page.getByTestId('list-row-brf-lonnen')).toContainText(note)
})

// A line's source on a small laptop screen: the quote as text, chips told apart, the page opened on the quote.
test.describe('a line\'s source at 1280×720', () => {
  test.use({ viewport: { width: 1280, height: 720 } })
  const QUOTES = ['Lastbalansering ska ingå för samtliga laddplatser', '6 st laddboxar monteras på vägg']

  async function open(page: Page) {
    await page.goto(`${P}/moment`)
    await page.getByTestId('post-1.3').click()
    return page.getByTestId('kallpanel')
  }

  test('the quote is visible text with its document and page, without hovering', async ({ page }) => {
    const viewer = (await open(page)).getByTestId('source-viewer')
    await expect(viewer.getByTestId('source-quote')).toBeVisible()
    await expect(viewer.getByTestId('source-quote')).toHaveText(`”${QUOTES[0]}”`)
    await expect(viewer.getByText('Beskrivning', { exact: true })).toBeVisible()
    await expect(viewer.getByText(/^Sida 1 av 2/)).toBeVisible()
  })

  test('two sources of one line have chips with different names', async ({ page }) => {
    const panel = await open(page)
    const chips = panel.getByRole('button', { name: /^Beskr\. s\. 1/ })
    await expect(chips).toHaveText(['Beskr. s. 1 · 1', 'Beskr. s. 1 · 2'])
    // the open row in Moment names them the same way
    await expect(page.getByTestId('post-1.3').locator('xpath=..').getByRole('button', { name: /^Beskr\. s\. 1/ })).toHaveText(['Beskr. s. 1 · 1', 'Beskr. s. 1 · 2'])
    await chips.nth(1).click()
    await expect(chips.nth(1)).toHaveAttribute('aria-pressed', 'true')
    await expect(panel.getByTestId('source-quote')).toHaveText(`”${QUOTES[1]}”`)
  })

  test('the viewer is at least 300 px tall and the highlight is wholly inside it', async ({ page }) => {
    const panel = await open(page)
    const viewer = panel.getByTestId('source-page')
    for (const i of [0, 1]) {
      await panel.getByRole('button', { name: /^Beskr\. s\. 1/ }).nth(i).click()
      await expect(panel.getByRole('button', { name: /^Beskr\. s\. 1/ }).nth(i)).toHaveAttribute('aria-pressed', 'true')
      expect((await viewer.boundingBox())!.height).toBeGreaterThanOrEqual(300)
      // the focused box is the shown quote alone, and it lies inside the part of the viewer you can see
      await expect(viewer.locator('[data-focus="true"]')).toHaveCount(1)
      await expect.poll(() => viewer.evaluate((v) => {
        const c = v.getBoundingClientRect(), b = v.querySelector('[data-focus="true"]')!.getBoundingClientRect()
        return b.width > 0 && b.left >= c.left && b.top >= c.top && b.right <= c.left + v.clientWidth && b.bottom <= c.top + v.clientHeight
      }), QUOTES[i]).toBe(true)
    }
  })
})

// Last: it stores a change, and every test before it reads the run as it came from the pipeline.
test('an edit is in /api/changes and survives cleared browser storage', async ({ browser }) => {
  const first = await browser.newContext()
  const page = await first.newPage()
  await page.goto('/')
  await expect(page.getByText('Brf Lönnen – Laddplatser').first()).toBeVisible()

  await page.goto(`${P}/moment`)
  await page.locator('#who').fill('Testare')
  await page.locator('#who').press('Enter')
  await expect(page.getByTestId('mo-total')).toContainText('25 h')
  await expect(page.getByTestId('save-status')).not.toContainText('Sparat')
  await page.getByTestId('post-1.1').click()
  await page.getByTestId('time-1.1').fill('2')
  await page.getByTestId('time-1.1').press('Enter')
  await expect(page.getByTestId('mo-total')).toContainText('28 h')
  await expect(page.getByTestId('save-status')).toHaveText('Sparat')

  const log = (await (await fetch(`${API}/api/changes`)).text()).split('\n').filter(Boolean).map((l) => JSON.parse(l))
  expect(log).toEqual([expect.objectContaining({
    slug: 'brf-lonnen', kind: 'override', key: '1.1', value: { t: 2 }, who: 'Testare',
    post: expect.objectContaining({ nr: '1.1', q: 6, unit: 'st', t: 1.5 }),
  })])
  await first.close()

  // a browser with nothing stored: the edit comes from the backend
  const fresh = await browser.newContext()
  const again = await fresh.newPage()
  await again.goto(`${P}/moment`)
  await expect(again.getByTestId('mo-total')).toContainText('28 h')
  await expect(again.getByTestId('post-1.1')).toContainText('6 st × 2 h = 12 h')
  await fresh.close()
})

// After the edit test, which expects the log to hold its one change.
test('"Något saknas" saves a report, from the tab or from a page, and it is listed after a reload', async ({ page }) => {
  await page.goto(`${P}/underlag`)
  await page.getByTestId('missing-open').click()
  await page.getByLabel('Vad saknas?').fill('Ritning över elcentralen saknas')
  await page.getByRole('button', { name: 'Spara' }).click()
  await page.getByTestId('ul-page-D1-1').hover()
  await page.getByTestId('ul-report-D1-1').click()
  await page.getByLabel('Vad saknas på Beskr. s. 1?').fill('Kabelvägar till laddplatserna')
  await page.getByRole('button', { name: 'Spara' }).click()
  await expect(page.getByTestId('save-status')).toHaveText('Sparat')

  const log = (await (await fetch(`${API}/api/changes`)).text()).split('\n').filter(Boolean).map((l) => JSON.parse(l))
  expect(log.filter((c) => c.kind === 'missing').map((c) => c.value)).toEqual([
    { text: 'Ritning över elcentralen saknas' }, { text: 'Kabelvägar till laddplatserna', d: 'D1', p: 1 }])

  await page.reload()
  const reports = page.getByTestId('missing-report')
  await expect(reports).toHaveCount(2)
  await expect(reports.nth(0)).toContainText('Ritning över elcentralen saknas')
  await expect(reports.nth(0)).toContainText('Hela underlaget')
  await expect(reports.nth(1)).toContainText('Kabelvägar till laddplatserna')
  await expect(reports.nth(1)).toContainText('Beskr. s. 1')
})
