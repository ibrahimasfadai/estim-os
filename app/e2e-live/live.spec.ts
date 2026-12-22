// The standing rules with the backend on: an estimator's edit is stored by the backend, not only in the browser, and
// nothing on screen is false or invented. The run in runs/brf-lonnen is invented and holds one of each hard case.
import { test, expect, type Page } from '@playwright/test'
import { cpSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { EMAIL } from './env'

const P = '/p/brf-lonnen'
/** Whether a dark box on the Källpanel's page lies on the line drawn at y percent of its height (b/lines/D1.json). */
const darkAt = (page: Page, sheet: string, y: number) => page.getByTestId('kallpanel').getByLabel(sheet).evaluate((s, y) => {
  const r = s.getBoundingClientRect()
  return [...s.querySelectorAll('[data-focus="true"]')].some((b) => Math.abs((b.getBoundingClientRect().top - r.top) / r.height * 100 - y) < 1)
}, y)
const SECOND = 10 // post 1.3's second quote, "6 st laddboxar monteras på vägg", on the line at 10 % of Beskrivning's page 1
/** The top of the line that holds a quote, in percent of its page's height (the run's b/lines/<doc>.json). */
const lineOf = (r: { d: string; p: number; q: string }) => {
  const pages = JSON.parse(readFileSync(new URL(`./runs/brf-lonnen/20260101-120000/b/lines/${r.d}.json`, import.meta.url), 'utf8')) as [number, number, number, number, string][][]
  return pages[r.p - 1].find((l) => r.q.startsWith(l[4]) || l[4].includes(r.q))![1]
}
/** What each remaining tab shows once its project has loaded. */
const TABS: [string, (p: Page) => ReturnType<Page['getByTestId']>][] = [
  ['oversikt', (p) => p.getByTestId('ov-total')],
  ['underlag', (p) => p.getByTestId('ul-doc-D1')],
  ['krav', (p) => p.getByTestId('krav-flt-all')],
  ['moment', (p) => p.getByTestId('sec-1')],
  ['inkop', (p) => p.getByTestId('inkop-list')],
  ['mangder', (p) => p.getByText('Inga mängder')],
  ['anbud', (p) => p.getByTestId('anbud-fragor')],
]
const FALSE = ['alla sidor är inlästa', 'Klart att skicka', 'Klar att skicka']
/** On every screen: that a row without a post costs nothing. Most such rows are contract terms, which can cost money.
 * Översikt's row "utförandekrav utan egen kostnad" is the prototype's word (#226). */
const NO_COST = ['utan kostnad', 'ingen kostnad']

/** On Leveranskrav: texts that would say the list is complete or covered, or that the tender holds only these rows.
 * The list holds what the reading found, and about one contract term in ten is not on it. */
const COMPLETE = ['Inget saknas', 'Allt är med', 'Allt täcks', 'Alla leveranskrav', 'Alla rader', 'kontroller stämmer', '0 saknas', 'Komplett', 'Klart', 'leveranskrav i underlaget']

async function noFalseText(page: Page, where: string) {
  const text = await page.locator('body').innerText()
  for (const s of FALSE) expect(text, `"${s}" on ${where}`).not.toContain(s)
  for (const s of NO_COST) expect(text.toLowerCase(), `"${s}" on ${where}`).not.toContain(s)
  if (!page.url().includes('/krav')) return
  for (const s of COMPLETE) expect(text, `"${s}" on ${where}`).not.toContain(s)
  // the count is of rows on the list, never a share
  await expect(page.getByTestId('krav-signed'), where).toHaveText(/^Signerade \d+ av \d+ rader/)
  expect(await page.getByTestId('krav-head').innerText(), where).not.toContain('%')
}

test('what pretends is gone, and its routes lead to a page that exists', async ({ page }) => {
  for (const path of ['/', '/koncern', '/nytt/las', '/finns-inte']) {
    await page.goto(path)
    await expect(page, path).toHaveURL(/:\d+\/$/)
    await expect(page.getByText('Brf Lönnen – Laddplatser').first()).toBeVisible()
  }
  await page.goto(`${P}/installningar`)
  await expect(page).toHaveURL(new RegExp(`${P}/oversikt$`))
  await expect(page.getByTestId('ov-total')).toBeVisible()

  const menu = page.getByRole('navigation', { name: 'Huvudmeny' })
  await expect(menu.getByRole('img', { name: 'Estim' })).toBeVisible()
  for (const t of ['Koncernöversikt', 'Inställningar']) await expect(menu.getByText(t, { exact: true }), t).toHaveCount(0)
  for (const t of ['Nytt projekt', 'Leveranskrav', 'Inköpslista', 'Anbud']) await expect(menu.getByText(t, { exact: true }), t).toBeVisible()
  await expect(page.getByText('Justera')).toHaveCount(0)

  // no way into Inställningar from a post
  await page.goto(`${P}/moment?sel=p:1.1`)
  await expect(page.getByTestId('post-tiden')).toBeVisible()
  await expect(page.getByTestId('kallpanel').getByRole('button', { name: 'Inställningar' })).toHaveCount(0)
})

test('Integration downloads the calculation and the purchase list, and says that no system connects yet', async ({ page }) => {
  const bundle = JSON.parse(readFileSync(new URL('./runs/brf-lonnen/20260101-120000/bundle.json', import.meta.url), 'utf8'))
  const name: string = bundle.meta.name
  const toast = page.getByTestId('toast')
  await page.goto(`${P}/oversikt`)
  await page.getByRole('button', { name: 'Integration' }).click()
  const dialog = page.getByRole('dialog', { name: 'Integration' })
  await expect(dialog.getByText('Moment, timmar och priser. Går att läsa in i Wikells.')).toBeVisible()
  let file = page.waitForEvent('download')
  await dialog.getByTestId('export-xlsx').click()
  expect((await file).suggestedFilename()).toBe(`${name}.xlsx`)
  await expect(toast).toHaveText(`${name}.xlsx är nedladdad.`)
  await expect(dialog.getByTestId('export-xlsx')).toHaveText('Nedladdad')

  // the purchase list holds Inköpslista's rows, a count Inköpslista shows as missing left empty
  await expect(dialog.getByText('5 artiklar med E-nummer och mängd. Läses in i Symbrio som inköpsförfrågan.')).toBeVisible()
  file = page.waitForEvent('download')
  await dialog.getByTestId('export-csv').click()
  const csv = await file
  expect(csv.suggestedFilename()).toBe(`${name}.csv`)
  expect(readFileSync(await csv.path(), 'utf8').split('\r\n')).toEqual(['\ufeffArtikel;Mängd;Enhet;E-nummer',
    'Laddbox Volta Home 11 kW med fast kabel;6;st;18 422 07', 'Vägghållare Volta VH 2;6;st;18 422 11',
    'Jordfelsbrytare typ B;6;st;', 'Kabel till laddbox;;m;', 'Laddbox Volta Home 11 kW, option;1;st;', ''])
  await expect(toast).toHaveText('Mängdlistan är nedladdad. Läs in den i Symbrio för att be grossisterna om pris.')
  await expect(dialog.getByTestId('export-csv')).toHaveText('Nedladdad')

  // no system is connected, and a click says so; each shows its logo
  const apps = dialog.getByTestId('export-app')
  await expect(apps).toHaveCount(4)
  await expect(apps).toContainText(['Wikells Byggberäkningar', 'Hantverksdata', 'Projektportalen', 'Symbrio'].map((a) => `${a}Inte anslutenAnslut`))
  await expect(apps.getByRole('img')).toHaveCount(2)
  for (const img of await apps.getByRole('img').all()) await expect.poll(() => img.evaluate((e) => (e as HTMLImageElement).naturalWidth), `${await img.getAttribute('alt')} loads`).toBeGreaterThan(0)
  for (const app of ['Wikells Byggberäkningar', 'Symbrio']) {
    await apps.filter({ hasText: app }).getByRole('button', { name: 'Anslut' }).click()
    await expect(toast).toHaveText(`${app} går inte att ansluta än.`)
  }
  // the toast is above the dialog: its × closes the toast, and the dialog stays
  const x = (await toast.getByRole('button', { name: 'Stäng' }).boundingBox())!
  await page.mouse.click(x.x + x.width / 2, x.y + x.height / 2)
  await expect(toast).toHaveCount(0)
  await expect(dialog).toBeVisible()
})

test('Start leads back to the project added last, with what is left to complete', async ({ page }) => {
  const [last] = (await (await page.request.get('/api/projects')).json()) as { id: string; name: string; reading?: object }[]
  await page.goto('/')
  const link = page.getByTestId('continue')
  await expect(link).toContainText(last.name)
  if (!last.reading) await expect(link).toHaveText(/ · (\d+ att komplettera|Inga öppna punkter) →$/)
  await link.click()
  await expect(page).toHaveURL(new RegExp(`/p/${last.id}/oversikt$`))
})

test('the list shows nothing below the header before the list is read, then says it has no projects and leads to a new one', async ({ page }) => {
  let answer = () => {}
  const read = new Promise<void>((r) => { answer = r })
  await page.route('**/api/projects', async (route) => { await read; await route.fulfill({ json: [] }) })
  await page.goto('/projekt')
  await expect(page.getByRole('heading', { name: 'Förfrågningar' })).toBeVisible()
  await expect(page.getByText('Anbudsdag')).toHaveCount(0)
  await expect(page.getByText('Inga förfrågningar här ännu.')).toHaveCount(0)
  answer()
  await expect(page.getByText('Inga förfrågningar här ännu.')).toBeVisible()
  await expect(page.getByText('Estim läser förfrågningsunderlaget', { exact: false })).toHaveCount(0)
  await page.getByRole('banner').getByRole('button', { name: 'Nytt projekt' }).click()
  await expect(page).toHaveURL(/\/nytt$/)
})

test('while the list cannot be read, the list and a project link say so in one sentence, count nothing, and show the list once it can', async ({ page }) => {
  await page.route('**/api/projects', (route) => route.fulfill({ status: 503, body: '' }))
  for (const path of ['/projekt', `${P}/oversikt`]) {
    await page.goto(path)
    await expect(page.getByTestId('projects-reconnecting'), path).toHaveText('Projekten kunde inte hämtas.')
    await expect(page.getByTestId('nav-projekt'), path).toHaveText('Förfrågningar')
  }
  await page.unroute('**/api/projects')
  await expect(page.getByTestId('ov-total')).toBeVisible({ timeout: 10_000 })
  await expect(page.getByTestId('projects-reconnecting')).toHaveCount(0)
})

test('a result that cannot be fetched says so in one grey line, and Försök igen reads the list again before it retries', async ({ page }) => {
  let down = true, lists = 0
  await page.route('**/api/projects', (route) => { lists++; return route.continue() })
  await page.route(`**/api${P.replace('/p/', '/projects/')}`, (route) => (down ? route.fulfill({ status: 503, body: '' }) : route.continue()))
  await page.goto(`${P}/oversikt`)
  await expect(page.getByText('Kalkylen kunde inte hämtas.')).toBeVisible({ timeout: 15_000 })
  await expect(page.getByText('Det gick inte att öppna resultatet')).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Ladda om sidan' })).toHaveCount(0)
  down = false
  const seen = lists
  await page.getByRole('button', { name: 'Försök igen' }).click()
  await expect(page.getByTestId('ov-total')).toBeVisible()
  expect(lists).toBeGreaterThan(seen)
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
  for (const k of ['K1', 'K2', 'K3', 'K4', 'K5', 'K6']) {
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
  // every question and reservation on Anbud
  await page.goto(`${P}/anbud`)
  for (const id of ['f:F1', 'f:F2', 'k:K2', 'f:F3']) {
    await page.getByTestId(`anbud-${id}`).click()
    await expect(page.getByTestId('kallpanel')).toBeVisible()
    await noFalseText(page, `anbud ${id}`)
  }
  // every product on Inköpslista
  await page.goto(`${P}/inkop`)
  for (const id of ['P1', 'P2', 'P3', 'P4', 'P5']) {
    await page.getByTestId(`inkop-${id}`).click()
    await expect(page.getByTestId('kallpanel')).toBeVisible()
    await noFalseText(page, `inkop ${id}`)
  }
})

test('each post states where its quantity comes from and whether it has a source', async ({ page }) => {
  await page.goto(`${P}/moment`)
  await expect(page.getByTestId('post-1.1')).toContainText('Står i underlaget')
  await expect(page.getByTestId('post-1.1')).toContainText('Beskr.')
  await expect(page.getByTestId('post-1.2')).toContainText('Inte i underlaget')
  await expect(page.getByTestId('post-1.2')).toContainText('Ingen källa kopplad')
  await expect(page.getByTestId('post-1.2').getByTitle('Antagen av estim')).toBeVisible()
  await expect(page.getByTestId('post-1.3')).toContainText('Inte i underlaget')
  await expect(page.getByTestId('post-1.3')).toContainText('Beskr.')
  await expect(page.getByTestId('post-1.3')).not.toContainText('Ingen källa')
  await expect(page.getByTestId('post-1.4')).toContainText('Saknar mängd')
  await expect(page.getByTestId('post-1.4')).toContainText('Mängd saknas i underlaget')
  await expect(page.getByTestId('post-1.4')).toContainText('– st')
  await expect(page.getByTestId('post-1.4')).not.toContainText(' h')

  await page.getByTestId('post-1.2').click()
  await expect(page.getByTestId('kallpanel')).toContainText('Ingen källa kopplad')

  await page.goto(`${P}/oversikt`)
  await expect(page.getByRole('heading', { name: 'Inte i underlaget' })).toBeVisible()
})

test('a requirement says "Ingen egen post" only when no post is linked', async ({ page }) => {
  await page.goto(`${P}/krav`)
  await expect(page.getByTestId('krav-flt-utan')).toHaveText('Utan post i kalkylen2')
  // a question with a post is linked: the row K2
  await expect(page.getByTestId('krav-flt-kalkyl')).toHaveText('Kopplade2')
  await expect(page.getByTestId('krav-flt-all')).toHaveText('Alla6')
  await expect(page.getByTestId('krav-head')).toContainText('6 leveranskrav')
  await expect(page.getByTestId('krav-head')).toContainText('2 kopplade')
  // under Utan post i kalkylen the chip names the fact, and a row carries neither status nor tag
  const k3 = page.getByTestId('krav-K3')
  await expect(k3).toContainText('Laddplatserna skyltas enligt beställarens anvisning.')
  for (const t of ['Ingen egen post', 'Kan påverka priset']) await expect(k3).not.toContainText(t)
  await page.getByTestId('krav-flt-all').click()
  await expect(page.getByTestId('krav-K1')).toContainText('Kopplad till kalkylen')
  await expect(page.getByTestId('krav-K2')).toContainText('Kopplad till kalkylen')
  await expect(page.getByTestId('krav-K2')).toContainText('1.3 Lastbalansering')
  for (const k of ['K1', 'K2']) await expect(page.getByTestId(`krav-${k}`)).toContainText('Kan påverka priset')
  for (const k of ['K3', 'K4']) {
    await expect(page.getByTestId(`krav-${k}`)).toContainText('Ingen egen post')
    await expect(page.getByTestId(`krav-${k}`)).toContainText('Kan påverka priset')
  }
  for (const row of await page.locator('[data-testid^="krav-K"]').all()) {
    const t = await row.innerText()
    expect(t.includes('Ingen egen post') && t.includes('Finns i'), t).toBe(false)
    expect(t, 'no internal id on a row').not.toMatch(/\bK\d/)
  }
  await page.getByTestId('krav-K2').click()
  await expect(page.getByTestId('kallpanel')).toContainText('Fråga till beställaren')
  await expect(page.getByTestId('kallpanel')).toContainText('Lastbalansering')

  // Översikt counts a question with a post as linked, in the prototype's rows
  await page.goto(`${P}/oversikt`)
  const read = page.getByRole('region', { name: 'Vad estim har läst' })
  await expect(read).toContainText('6leveranskrav')
  await expect(read).toContainText('2kopplade till post, fråga eller risk')
  await expect(read).toContainText('2utan post, kan påverka priset')
})

test('after its X the Källpanel opens again on a click on a post or a requirement, and not on a fold; a page link opens Underlag', async ({ page }) => {
  const panel = page.getByTestId('kallpanel')
  const close = async () => {
    await panel.getByRole('button', { name: 'Dölj källpanelen' }).click()
    await expect(panel).toHaveCount(0)
  }
  await page.goto(`${P}/moment`)
  await page.getByTestId('post-1.1').click()
  await close()
  await page.getByTestId('post-1.1').click()
  await expect(panel).toContainText('Post 1.1')
  await close()
  await page.getByTestId('sec-1').click()
  await expect(page).toHaveURL(/sel=s%3A/)
  await expect(panel).toHaveCount(0)
  await page.getByTestId('post-1.3').click()
  await expect(panel.getByLabel('Beskrivning, sida 1')).toBeVisible()
  await expect(panel.getByTestId('source-page').locator('[data-focus="true"]').first()).toBeVisible()

  await close()
  await page.goto(`${P}/oversikt`)
  await page.getByTestId('ov-before-1.2').click()
  await expect(panel).toContainText('Post 1.2')

  await page.goto(`${P}/krav`)
  await page.getByTestId('krav-flt-all').click()
  await page.getByTestId('krav-K1').click()
  await close()
  await page.getByTestId('krav-K2').click()
  await expect(page).toHaveURL(/sel=k%3AK2/)
  await expect(panel.getByTestId('source-page')).toBeVisible()
  await close()
  // a page link opens its page in Underlag, which shows it without the Källpanel
  await page.getByTestId('krav-K2').getByRole('button', { name: 'Beskr. s. 1', exact: true }).click()
  await expect(page).toHaveURL(/\/underlag\?doc=D1&page=1&sel=k%3AK2$/)
  await expect(page.getByTestId('ul-view').locator('[data-focus="true"]').first()).toBeVisible()
  await expect(panel).toHaveCount(0)
})

test('Översikt counts the pages and names the drawing that was not read, and Underlag names it with what to do', async ({ page }) => {
  await page.goto(`${P}/oversikt`)
  const read = page.getByRole('region', { name: 'Vad estim har läst' })
  await expect(read).toContainText(/2\s*sidor/) // the number and its unit are apart by a margin, not a space
  const unread = read.getByTestId('ov-gap-unread')
  await expect(unread).toContainText('Kunde inte läsas')
  await expect(unread).toContainText('Plan garage.dwg')
  await unread.click()
  await expect(page).toHaveURL(new RegExp(`${P}/underlag$`))
  const file = page.locator('#ul-unread')
  await expect(file).toHaveAttribute('data-testid', 'ul-unread-file')
  await expect(page.getByTestId('ul-unread-file')).toHaveCount(1)
  await expect(file).toContainText('Plan garage.dwg')
  await expect(file).toContainText('Ritning · DWG läses inte')
  await expect(file).toContainText('Kunde inte läsas')
})

test('a result built before the file check counts its unread file once, with the reading\'s file check beside it', async ({ page }) => {
  // a reading stored before the file check, as --only or a continue that stops before the result leaves it: the old
  // result, which names the unread file in a group of its own, and beside it the reading's files.json
  const runs = join(process.env.ESTIM_LIVE_STATE!, 'runs')
  const run = join(runs, 'brf-lonnen-fore', '20260101-120000')
  cpSync(join(runs, 'brf-lonnen', '20260101-120000'), run, { recursive: true })
  rmSync(join(run, 'b', 'files.json'), { force: true })
  const b = JSON.parse(readFileSync(join(run, 'bundle.json'), 'utf8'))
  writeFileSync(join(run, 'bundle.json'), JSON.stringify({
    ...b, meta: { ...b.meta, id: 'brf-lonnen-fore', name: 'Brf Lönnen – före filkontrollen' },
    unrendered: [{ label: 'DWG', files: 1, note: 'Filformatet kan inte läsas; innehållet är inte med i kalkylen.' }],
  }))
  writeFileSync(join(run, 'files.json'), JSON.stringify([
    { name: 'Beskrivning.pdf', bytes: 0, kind: 'pdf', pages: 2 },
    { name: 'Plan garage.dwg', bytes: 0, kind: 'unread', pages: 0, why: 'a DWG drawing is not read; as a PDF it is', reason: 'dwg' },
  ]))
  try {
    await page.goto('/p/brf-lonnen-fore/oversikt')
    const unread = page.getByRole('region', { name: 'Vad estim har läst' }).getByTestId('ov-gap-unread')
    await expect(unread).toContainText('DWG')
    await expect(unread).not.toContainText('Plan garage.dwg')
    await page.goto('/p/brf-lonnen-fore/underlag')
    await expect(page.locator('#ul-unread')).toContainText('DWG')
    await expect(page.locator('#ul-unread')).toContainText('Kunde inte läsas')
    await expect(page.getByTestId('ul-unread-row')).toHaveCount(1)
    await expect(page.getByTestId('ul-unread-file')).toHaveCount(0)
  } finally {
    rmSync(join(runs, 'brf-lonnen-fore'), { recursive: true, force: true })
  }
})

test('Underlag lists each document with what its pages gave, then the file that was not read, then what is missing', async ({ page }) => {
  await page.goto(`${P}/underlag`)
  const order = page.locator('[data-testid^="ul-doc-"], [data-testid^="ul-unread-"], [data-testid^="flag-"]')
  await expect(order.first()).toBeVisible()
  expect(await order.evaluateAll((els) => els.map((e) => (e as HTMLElement).dataset.testid))).toEqual(['ul-doc-D1', 'ul-unread-file', 'flag-F1'])
  const d1 = page.getByTestId('ul-doc-D1')
  await expect(d1).toContainText('PDF')
  await expect(d1).toContainText('2 sidor')
  await expect(d1).toContainText('6 poster')
  // the page without text gave nothing, and the row counts it
  await expect(d1).toContainText('1 sida rör inte el')
  await expect(page.getByTestId('ul-unread-file')).toContainText('Plan garage.dwg')
  await expect(page.getByTestId('ul-unread-file')).toContainText('Kunde inte läsas')
  await expect(page.getByTestId('flag-F1')).toContainText('Ritning E-01 saknas')

  const aside = page.getByRole('complementary', { name: 'Sidan' })
  await expect(aside).toContainText('2 filer · 2 sidor')
  await expect(aside).toContainText('Gav poster1')
  await expect(aside).toContainText('Inget för el1')
  await expect(aside).toContainText('Handlingar som saknas1')
  await expect(aside).not.toContainText('Leveranskrav utan post')

  // the document opens here, in the one-file view at its first page
  await d1.click()
  await expect(page).toHaveURL(/\/underlag\?doc=D1&page=1$/)
  await expect(page.getByTestId('ul-view')).toContainText('Sida 1 av 2')
})

test('a requirement set aside says why in the Källpanel, and not that another contractor does it', async ({ page }) => {
  await page.goto(`${P}/krav`)
  await page.getByTestId('krav-flt-all').click()
  const k5 = page.getByTestId('krav-K5')
  await expect(k5).toContainText('Ingen egen post')
  await expect(k5).not.toContainText('Annan entreprenad')
  await expect(k5).not.toContainText('Beställaren numrerar platserna själv.')
  await k5.click()
  await expect(page.getByTestId('kallpanel')).toContainText('Beställaren numrerar platserna själv.')
})

test('a condition comes after work and material, has no post of its own and is not said to affect the price', async ({ page }) => {
  await page.goto(`${P}/krav`)
  await expect(page.getByTestId('krav-flt-utan')).toHaveText('Utan post i kalkylen2')
  await page.getByTestId('krav-flt-all').click()
  const ids = await page.locator('[data-testid^="krav-K"]').evaluateAll((els) => els.map((e) => (e as HTMLElement).dataset.testid))
  expect(ids).toEqual(['krav-K1', 'krav-K2', 'krav-K3', 'krav-K4', 'krav-K5', 'krav-K6'])
  const k6 = page.getByTestId('krav-K6')
  await expect(k6).toContainText('Ingen egen post')
  await expect(k6).not.toContainText('Kan påverka priset')
  await expect(k6).not.toContainText('Utan post')
  await k6.click()
  await expect(page.getByTestId('kallpanel')).toContainText('Leveranskrav · Villkor')
  await expect(page.getByTestId('kallpanel')).toContainText('Ingen egen post')
  await expect(page.getByTestId('kallpanel')).not.toContainText('Utan post')

  await page.goto(`${P}/oversikt`)
  const read = page.getByRole('region', { name: 'Vad estim har läst' })
  await expect(read).toContainText('2utförandekrav utan egen kostnad')
  await expect(read).toContainText('2utan post, kan påverka priset')
})

test('a row names the posts it is in, and a post opens in the Källpanel with its sources and keeps the list', async ({ page }) => {
  await page.goto(`${P}/krav`)
  await page.getByTestId('krav-flt-all').click()
  const k2 = page.getByTestId('krav-K2')
  await expect(k2).toContainText('Finns i')
  await k2.getByRole('button', { name: '1.3 Lastbalansering' }).click()
  const panel = page.getByTestId('kallpanel')
  await expect(panel).toContainText('Post 1.3')
  await expect(page).toHaveURL(/sel=p%3A1\.3|sel=p:1\.3/)
  await expect(page.locator('[data-testid^="krav-K"]')).toHaveCount(6)
  // the post opens on its page in the Källpanel, and its second source's line is dark
  await expect(panel.getByLabel('Beskrivning, sida 1')).toBeVisible()
  await expect.poll(() => darkAt(page, 'Beskrivning, sida 1', SECOND)).toBe(true)
})

test('the hours show what rests on assumed quantities, Moment shows only those posts, and a result with none says nothing', async ({ page }) => {
  await page.goto(`${P}/oversikt`)
  await expect(page.getByRole('region', { name: 'Timmar' })).toContainText('Inte i underlaget16h')
  const before = page.getByRole('region', { name: 'Inte i underlaget' })
  await expect(before.getByTestId('ov-before-1.2')).toContainText('40 % av totalen')
  await expect(before.getByTestId('ov-before-1.3')).toContainText('13 % av totalen')
  await page.goto(`${P}/moment?mangd=antagen`)
  const set = page.getByTestId('mo-set')
  await expect(set).toContainText('Inte i underlaget · 2 poster')
  for (const nr of ['1.2', '1.3']) await expect(page.getByTestId(`post-${nr}`), nr).toBeVisible()
  for (const nr of ['1.1', '1.4', '1.5', '1.6', '1.7']) await expect(page.getByTestId(`post-${nr}`), nr).toHaveCount(0)
  await set.getByRole('button', { name: 'Visa alla' }).click()
  await expect(page).toHaveURL(new RegExp(`${P}/moment$`))
  await expect(set).toHaveCount(0)
  await expect(page.getByTestId('post-1.1')).toBeVisible()

  // every quantity of this result is stated
  await page.goto('/p/kv-asken/oversikt')
  await expect(page.getByTestId('ov-total')).toBeVisible()
  await expect(page.getByRole('region', { name: 'Inte i underlaget' })).toHaveCount(0)
  await expect(page.locator('main')).not.toContainText('antagna mängder')
  await page.goto('/p/kv-asken/moment')
  await expect(page.getByTestId('post-1.1')).toBeVisible()
  await expect(page.getByTestId('mo-set')).toHaveCount(0)
})

test('every hours total names the post it leaves out', async ({ page }) => {
  await page.goto(`${P}/oversikt`)
  const hours = page.getByRole('region', { name: 'Timmar' })
  await expect(hours.getByTestId('ov-total')).toHaveText('30h')
  await expect(hours.getByTestId('ov-unknown')).toHaveText('1 post saknar mängd→')
  await expect(hours.getByTestId('ov-outside')).toHaveText('+ 1 post utanför totalen, ≈ 1,5 h enligt schablon→')
  await expect(page.getByRole('region', { name: 'Inte i underlaget' })).toContainText('1 post saknar mängd')
  await expect(page.getByTestId('save-status')).not.toContainText('Sparat')
})

test('Bemanning och tidplan shows the weeks for the reading\'s crew, and the crews beside it', async ({ page }) => {
  await page.goto(`${P}/oversikt`)
  const crew = page.getByRole('region', { name: 'Bemanning och tidplan' })
  await expect(crew.getByTestId('ov-mont')).toHaveText('1 montör')
  await expect(crew.getByTestId('ov-weeks')).toHaveText('≈ 1veckor')
  await expect(crew.getByRole('button', { name: 'Färre montörer' })).toBeDisabled()
  await expect(crew.getByRole('button', { pressed: true })).toHaveText('1 montör1 v')
  await expect(crew.getByRole('button', { name: '3 montörer' })).toHaveText('3 montörer1 v')
})

// A line's source on a small laptop screen: the page named and opened on the quote's box, one chip per page (D63).
test.describe('a line\'s source at 1280×720', () => {
  test.use({ viewport: { width: 1280, height: 720 } })
  const QUOTES = ['Lastbalansering ska ingå för samtliga laddplatser', '6 st laddboxar monteras på vägg']

  async function open(page: Page) {
    await page.goto(`${P}/moment`)
    await page.getByTestId('post-1.3').click()
    return page.getByTestId('kallpanel')
  }

  test('the source names its document and page, without hovering, and the panel prints no quote', async ({ page }) => {
    const panel = await open(page)
    const viewer = panel.getByTestId('source-viewer')
    await expect(viewer.getByText('Beskrivning', { exact: true })).toBeVisible()
    await expect(viewer.getByText(/^Sida 1 av 2/)).toBeVisible()
    await expect(panel.getByTestId('source-page').locator('[data-focus="true"]').first()).toBeVisible()
    for (const q of QUOTES) await expect(panel).not.toContainText(q)
  })

  test('two sources of one line on one page are one chip in each row of the panel and one name on the Moment row', async ({ page }) => {
    const panel = await open(page)
    // Leveranskravet and the row of every source under the card
    const chips = panel.getByRole('button', { name: /^Beskr\. s\. 1/ })
    await expect(chips).toHaveText(['Beskr. s. 1', 'Beskr. s. 1'])
    for (const chip of await chips.all()) await expect(chip).toHaveAttribute('aria-pressed', 'true')
    await expect(panel.getByTestId('post-refs').getByRole('button')).toHaveText(['Beskr. s. 1'])
    const row = page.getByTestId('post-1.3')
    await expect(row).toContainText('Beskr. s. 1')
    await expect(row).not.toContainText(/Beskr\. s\. 1 · \d/)
    await expect(row.locator('xpath=..').getByRole('button', { name: /^Beskr\./ })).toHaveCount(0)
  })

  test('the viewer is at least 300 px tall and it opens with the shown quote\'s box wholly inside it', async ({ page }) => {
    const panel = await open(page)
    const viewer = panel.getByTestId('source-page')
    await expect(viewer.locator('[data-focus="true"]').first()).toBeVisible()
    expect((await viewer.boundingBox())!.height).toBeGreaterThanOrEqual(300)
    await expect.poll(() => viewer.evaluate((v) => {
      const c = v.getBoundingClientRect(), b = v.querySelector('[data-focus="true"]')!.getBoundingClientRect()
      return b.width > 0 && b.left >= c.left && b.top >= c.top && b.right <= c.left + v.clientWidth && b.bottom <= c.top + v.clientHeight
    }), QUOTES[0]).toBe(true)
  })
})

test('a section shows its posts dark on the page, each tagged with its number, and no hit', async ({ page }) => {
  await page.goto(`${P}/moment?sel=s:1`)
  const view = page.getByTestId('kallpanel').getByTestId('source-page')
  await expect(view.locator('[data-focus="true"]').filter({ hasText: /^1\.\d+$/ }).first()).toBeVisible()
  await expect(view.locator('[aria-label="Sökträff"]')).toHaveCount(0)
})

// A page that fails to come stays a white sheet with its boxes, and the estimator stays in the project (D62). This run
// has no private session, so the page is an <img>; that a refused page fetched in a private session leaves no project
// is in src/projects/index.test.ts.
for (const status of [403, 404]) {
  test(`a page answered ${status} is a white sheet with its boxes, and the project stays open`, async ({ page }) => {
    await page.route('**/pages/*.webp', (r) => r.fulfill({ status }))
    await page.goto(`${P}/moment`)
    await page.getByTestId('post-1.3').click()
    const panel = page.getByTestId('kallpanel')
    await expect(panel.getByLabel('Beskrivning, sida 1')).toBeVisible()
    await expect(panel.getByTestId('source-page').locator('[data-focus="true"]').first()).toBeVisible()
    await expect(panel.getByTestId('source-page').locator('img')).toHaveCount(0)
    await expect(page).toHaveURL(new RegExp(`${P}/moment`))
  })
}

// Anbud on a result without a tender form: the questions and the reservations, each with its source, ready to copy.
test.describe('Anbud', () => {
  test.use({ permissions: ['clipboard-read', 'clipboard-write'] })
  type Item = { id: string; title: string; desc?: string; text?: string; refs: { d: string; p: number; q: string }[] }
  const bundle = async (page: Page) => (await (await page.request.get('/api/projects/brf-lonnen')).json()) as { docs: { id: string; name: string }[]; flags: (Item & { kind: string })[]; krav: (Item & { status: string; posts?: string[] })[] }

  test('opens from the menu, and every flag is a question or a reservation with a source that opens', async ({ page }) => {
    const b = await bundle(page)
    expect(b.flags.map((f) => f.kind).sort()).toEqual(['motstrid', 'notering', 'saknas'])
    await page.goto(`${P}/oversikt`)
    await page.getByRole('navigation', { name: 'Projektets delar' }).getByTestId('ptab-anbud').click()
    await expect(page).toHaveURL(new RegExp(`${P}/anbud$`))

    const rows = (list: string) => page.getByTestId(`anbud-${list}`).locator('[data-testid^="anbud-f:"], [data-testid^="anbud-k:"]')
    await expect(rows('fragor')).toHaveCount(3)
    expect(await rows('fragor').evaluateAll((els) => els.map((e) => (e as HTMLElement).dataset.testid))).toEqual(['anbud-f:F1', 'anbud-f:F2', 'anbud-k:K2'])
    await expect(rows('forbehall')).toHaveCount(1)
    await expect(rows('forbehall').first()).toHaveAttribute('data-testid', 'anbud-f:F3')

    const items = [...b.flags.map((f) => ({ ...f, sel: `f:${f.id}` })), ...b.krav.filter((k) => k.status === 'fraga' && k.posts?.length).map((k) => ({ ...k, title: k.text!, sel: `k:${k.id}` }))]
    const panel = page.getByTestId('kallpanel')
    for (const it of items) {
      const row = page.getByTestId(`anbud-${it.sel}`)
      await expect(row).toContainText(it.title)
      const links = row.getByRole('button')
      await expect(links, it.sel).toHaveCount(it.refs.length)
      for (const [i, r] of it.refs.entries()) {
        await links.nth(i).click()
        const sheet = `${b.docs.find((d) => d.id === r.d)!.name}, sida ${r.p}`
        await expect(panel.getByLabel(sheet), `${it.sel} source ${i + 1}`).toBeVisible()
        await expect.poll(() => darkAt(page, sheet, lineOf(r)), `${it.sel} source ${i + 1} on its line`).toBe(true)
        await expect(panel).toContainText(it.title)
      }
    }
  })

  test('each list copies as text that holds every item with its source', async ({ page }) => {
    const b = await bundle(page)
    await page.goto(`${P}/anbud`)
    const copied = async (id: string) => {
      await page.getByTestId(`anbud-copy-${id}`).click()
      await expect(page.getByTestId(`anbud-copy-${id}`)).toHaveText('Kopierat')
      return page.evaluate(() => navigator.clipboard.readText())
    }
    const fragor = await copied('fragor'), forbehall = await copied('forbehall')
    expect(fragor).toBe([
      'Frågor till beställaren',
      '1. Ritning E-01 saknas\nEnligt Beskrivning s. 1 redovisas laddplatsernas placering på ritning E-01, som inte finns i underlaget. Kabellängderna är antagna.\nKälla: Beskrivning s. 1',
      '2. Effekt per laddbox: 11 kW mot 22 kW\nLaddboxarna anges till 11 kW men avsäkras för 22 kW. Vilket som gäller avgör kabelarean.\nKälla: Beskrivning s. 1',
      '3. Lastbalansering för samtliga laddplatser.\nKälla: Beskrivning s. 1',
    ].join('\n\n'))
    expect(forbehall).toBe([
      'Förbehåll i anbudet',
      '1. Arbete i garage i drift\nGaraget används medan arbetet pågår. Avstängning och skydd av parkerade bilar ingår inte i timmarna.\nKälla: Beskrivning s. 1',
    ].join('\n\n'))
    // the result names its document D1 in F1's desc; the copy names it as the source line does
    for (const f of b.flags) expect(fragor + forbehall, f.id).toContain(`${f.title}\n${f.desc.replace('D1', 'Beskrivning')}\nKälla: Beskrivning s. 1`)
  })

  test('without a tender form: no price field, no empty form, and nothing says it is ready to send', async ({ page }) => {
    await page.goto(`${P}/anbud`)
    await expect(page.getByTestId('anbud-fragor')).toBeVisible()
    await expect(page.locator('[data-testid^="anbud-field-"]')).toHaveCount(0)
    await expect(page.getByTestId('anbud-doc')).toHaveCount(0)
    await expect(page.getByTestId('export-xlsx-form')).toHaveCount(0)
    await noFalseText(page, 'anbud')
  })
})

// Inköpslista: one row per product of the result. The invented tender holds the three errors the December review
// found on a real result: a product whose post reads as labour, a charger whose name says kabel, and labour that no
// product names.
test.describe('Inköpslista', () => {
  type Product = { id: string; code: string; name: string; maker?: string; posts: string[]; q: number | null; unit: string; lvl: string; refs: { d: string; p: number; q: string }[] }
  const result = async (page: Page) => (await (await page.request.get('/api/projects/brf-lonnen')).json()) as { docs: { id: string; name: string }[]; products: Product[]; posts: { nr: string; name: string }[] }

  test('opens from the menu, and every product is a row with its posts, its count, its make and sources that open on the quote', async ({ page }) => {
    const { products, docs } = await result(page)
    expect(products.map((p) => p.id)).toEqual(['P1', 'P2', 'P3', 'P4', 'P5'])
    await page.goto(`${P}/oversikt`)
    await page.getByRole('navigation', { name: 'Projektets delar' }).getByTestId('ptab-inkop').click()
    await expect(page).toHaveURL(new RegExp(`${P}/inkop$`))
    await expect(page.getByTestId('inkop-list')).toContainText('5 produkter')
    await expect(page.getByTestId('inkop-list')).not.toContainText('E-nummer')

    const panel = page.getByTestId('kallpanel')
    expect(await page.getByTestId('inkop-list').locator('[data-testid^="inkop-P"]').evaluateAll((els) => els.map((e) => (e as HTMLElement).dataset.testid))).toEqual(products.map((p) => `inkop-${p.id}`))
    for (const p of products) {
      const row = page.getByTestId(`inkop-${p.id}`)
      await expect(row).toContainText(p.name)
      await expect(row.getByTestId('inkop-nr'), p.id).toHaveText(p.posts.join(''))
      await expect(row.getByTestId('inkop-q'), p.id).toHaveText(p.q == null || p.lvl === 'SM' ? '–' : String(p.q))
      await expect(row, p.id).toContainText(p.maker ?? 'Fabrikat anges inte')
      await expect(row).toContainText(p.unit)
      // the pages show under a known make
      const refs = p.maker ? p.refs : []
      const links = row.getByTestId('inkop-src').getByRole('button')
      await expect(links, p.id).toHaveCount(refs.length)
      for (const [i, r] of refs.entries()) {
        await links.nth(i).click()
        const sheet = `${docs.find((d) => d.id === r.d)!.name}, sida ${r.p}`
        await expect(panel.getByLabel(sheet), `${p.id} source ${i + 1}`).toBeVisible()
        await expect.poll(() => darkAt(page, sheet, lineOf(r)), `${p.id} source ${i + 1} on its line`).toBe(true)
        await expect(panel).toContainText(p.name)
      }
    }
    await expect(page.getByTestId('inkop-P2')).toContainText('Inte i underlaget')
    // a code shows only where a quote of the product prints it: on the page and on the card, and never in the row
    await expect(page.getByTestId('inkop-P3')).not.toContainText('JFB typ B')
    for (const [id, tag, onCard] of [['P1', 'Home 11', 1], ['P3', 'Träff', 0]] as const) {
      const { name, code } = products.find((p) => p.id === id) as Product
      await page.getByTestId(`inkop-${id}`).getByText(name, { exact: true }).click()
      await expect(panel.getByTestId('source-page').locator(`[data-focus="true"][aria-label="${tag === 'Träff' ? 'Sökträff' : name}"]`).first(), `${id} tag on the page`).toHaveText(tag)
      const card = panel.locator('.card').filter({ has: page.getByText(name, { exact: true }) })
      await expect(card, `${id} card`).toHaveCount(1)
      await expect(card.getByText(code, { exact: true }), `${id} code on the card`).toHaveCount(onCard)
    }
    await expect(page.getByTestId('inkop-P4')).not.toContainText('Ingen källa kopplad')
    // a count the reading marks unknown (SM) reads as missing, also when it carries a number
    await expect(page.getByTestId('inkop-P4').getByText('Mängd saknas', { exact: true })).toBeVisible()
    await expect(page.getByTestId('inkop-P4').getByTestId('inkop-q')).toHaveText('–')
    await expect(page.getByTestId('inkop-P5')).toContainText('Option, utanför totalen')
    await expect(page.getByTestId('inkop-P1')).not.toContainText('Option')
  })

  test('December review: a product whose post reads as labour is on the list under that post', async ({ page }) => {
    const { posts } = await result(page)
    expect(posts.find((p) => p.nr === '1.5')?.name).toBe('Håltagning och montage av vägghållare')
    await page.goto(`${P}/inkop`)
    await expect(page.getByRole('heading', { name: 'Vad behöver köpas in' })).toBeVisible()
    await expect(page.getByText('Vägghållare Volta VH 2', { exact: true })).toBeVisible()
    await expect(page.getByTestId('inkop-P2').getByTestId('inkop-nr')).toHaveText('1.5')
  })

  test('December review: no product is put in a group the result does not give, such as a charger under Kabel', async ({ page }) => {
    const { posts } = await result(page)
    expect(posts.find((p) => p.nr === '1.1')?.name).toBe('Laddbox med fast kabel, på vägg')
    await page.goto(`${P}/inkop`)
    await expect(page.getByText('Laddbox Volta Home 11 kW med fast kabel', { exact: true })).toBeVisible()
    const headings = await page.locator('h2').evaluateAll((els) => els.filter((e) => !e.closest('[data-testid="kallpanel"]')).map((e) => e.textContent))
    expect(headings).toEqual(['Vad behöver köpas in'])
  })

  test('December review: labour that no product names is not on the list', async ({ page }) => {
    const { posts, products } = await result(page)
    expect(posts.find((p) => p.nr === '1.6')?.name).toBe('Driftsättning och konfigurering')
    expect(products.some((p) => p.name.includes('Driftsättning'))).toBe(false)
    await page.goto(`${P}/inkop`)
    await expect(page.getByText('Laddbox Volta Home 11 kW med fast kabel', { exact: true })).toBeVisible()
    await expect(page.getByText('Driftsättning och konfigurering', { exact: true })).toHaveCount(0)
  })
})

// Last: it stores a change, and every test before it reads the run as it came from the pipeline.
test('an edit is in /api/changes and survives cleared browser storage', async ({ browser }) => {
  const first = await browser.newContext()
  const page = await first.newPage()
  await page.goto('/')
  await expect(page.getByText('Brf Lönnen – Laddplatser').first()).toBeVisible()

  await page.goto(`${P}/moment`)
  await expect(page.getByTestId('sec-1')).toContainText('30 h')
  await expect(page.getByTestId('save-status')).not.toContainText('Sparat')
  await page.getByTestId('post-1.1').click()
  // Escape puts the figure back and stores nothing, and Enter stores once
  await page.getByTestId('time-1.1').fill('9')
  await page.getByTestId('time-1.1').press('Escape')
  await expect(page.getByTestId('time-1.1')).toHaveValue('1,5')
  // a field left as it was stores nothing, and the same figure typed on purpose is stored
  await page.getByTestId('qty-1.1').focus()
  await page.getByTestId('qty-1.1').blur()
  await expect(page.getByTestId('changed-1.1')).toHaveCount(0)
  await page.getByTestId('qty-1.1').fill('6')
  await page.getByTestId('qty-1.1').press('Enter')
  await expect(page.getByTestId('changed-1.1')).toHaveText('Ändrad av dig')
  await page.getByTestId('time-1.1').fill('2')
  await page.getByTestId('time-1.1').press('Enter')
  await expect(page.getByTestId('sec-1')).toContainText('33 h')
  await expect(page.getByTestId('save-status')).toHaveText('Sparat')

  const log = (await (await page.request.get('/api/changes')).text()).split('\n').filter(Boolean).map((l) => JSON.parse(l))
  const post = expect.objectContaining({ nr: '1.1', q: 6, unit: 'st', t: 1.5 })
  expect(log).toEqual([
    expect.objectContaining({ slug: 'brf-lonnen', kind: 'override', key: '1.1', value: { q: 6 }, who: EMAIL, post }),
    expect.objectContaining({ slug: 'brf-lonnen', kind: 'override', key: '1.1', value: { t: 2 }, who: EMAIL, post }),
  ])
  await first.close()

  // a browser with nothing stored: the edit comes from the backend
  const fresh = await browser.newContext()
  const again = await fresh.newPage()
  await again.goto(`${P}/moment`)
  await expect(again.getByTestId('sec-1')).toContainText('33 h')
  await expect(again.getByTestId('post-1.1')).toContainText('6 st × 2 h = 12 h')
  await fresh.close()
})

// After the edit test, which expects the log to hold only its change.
test('a row is signed "Stämmer", another "Stämmer inte" with what is missing, and both survive cleared browser storage', async ({ browser }) => {
  const first = await browser.newContext()
  const page = await first.newPage()
  await page.goto(`${P}/krav`)
  await page.getByTestId('krav-flt-all').click()
  const count = page.getByTestId('krav-signed')
  await expect(count).toHaveText('Signerade 0 av 6 rader')

  await page.getByTestId('krav-K1').click()
  const k1 = page.getByTestId('krav-detail-K1')
  await k1.getByRole('button', { name: 'Stämmer', exact: true }).click()
  await expect(page.getByTestId('signoff-K1')).toContainText('Stämmer')
  await page.getByTestId('krav-K3').click()
  const k3 = page.getByTestId('krav-detail-K3')
  await k3.getByRole('button', { name: 'Stämmer inte' }).click()
  await k3.getByLabel('Vad saknas?').fill('Skyltning av de sex platserna')
  await k3.getByRole('button', { name: 'Spara' }).click()
  await expect(count).toHaveText('Signerade 2 av 6 rader · 1 stämmer inte')
  await expect(page.getByTestId('save-status')).toHaveText('Sparat')

  const log = (await (await page.request.get('/api/changes')).text()).split('\n').filter(Boolean).map((l) => JSON.parse(l))
  expect(log.filter((c) => c.kind === 'signoff').map((c) => [c.key, c.value, c.who])).toEqual([
    ['K1', { ok: true }, EMAIL], ['K3', { ok: false, text: 'Skyltning av de sex platserna' }, EMAIL]])
  await first.close()

  // a browser with nothing stored: the sign-offs come from the backend
  const fresh = await browser.newContext()
  const again = await fresh.newPage()
  await again.goto(`${P}/krav`)
  // the list the tab opens on shows a signed row's sign-off too
  await expect(again.getByTestId('krav-sign-K3')).toHaveText('Stämmer inte')
  await again.getByTestId('krav-flt-all').click()
  await expect(again.getByTestId('krav-signed')).toHaveText('Signerade 2 av 6 rader · 1 stämmer inte')
  await expect(again.getByTestId('krav-sign-K1')).toHaveText('Stämmer')
  await expect(again.getByTestId('krav-sign-K3')).toHaveText('Stämmer inte')
  await noFalseText(again, 'krav, signed')
  // a filter narrows the rows shown, never the count of the list
  await again.getByTestId('krav-flt-osign').click()
  await expect(again.getByTestId('krav-flt-osign')).toHaveText('Inte signerade4')
  await expect(again.locator('[data-testid^="krav-K"]')).toHaveCount(4)
  await expect(again.getByTestId('krav-signed')).toHaveText('Signerade 2 av 6 rader · 1 stämmer inte')
  await again.getByTestId('krav-flt-fel').click()
  await expect(again.locator('[data-testid^="krav-K"]')).toHaveCount(1)
  await expect(again.getByTestId('krav-signed')).toHaveText('Signerade 2 av 6 rader · 1 stämmer inte')
  await again.getByTestId('krav-K3').click()
  await expect(again.getByTestId('signoff-K3')).toContainText('Skyltning av de sex platserna')
  await fresh.close()
})

test('undoing a sign-off lowers the count, also after a reload', async ({ page }) => {
  await page.goto(`${P}/krav?sel=k:K1`)
  await page.getByTestId('krav-flt-all').click()
  const count = page.getByTestId('krav-signed')
  await expect(count).toHaveText('Signerade 2 av 6 rader · 1 stämmer inte')
  await page.getByTestId('signoff-K1').getByRole('button', { name: 'Ångra' }).click()
  await expect(count).toHaveText('Signerade 1 av 6 rader · 1 stämmer inte')
  await expect(page.getByTestId('krav-detail-K1').getByRole('button', { name: 'Stämmer', exact: true })).toBeVisible()
  await expect(page.getByTestId('save-status')).toHaveText('Sparat')
  await page.reload()
  await page.getByTestId('krav-flt-all').click()
  await expect(count).toHaveText('Signerade 1 av 6 rader · 1 stämmer inte')
  await expect(page.getByTestId('krav-sign-K1')).toHaveCount(0)
})

test('a comment on a post is kept after a reload, and is changed and removed', async ({ browser }) => {
  const [text, changed] = ['Ritningen visar 40 m kabel', 'Ritningen visar 45 m kabel']
  const first = await browser.newContext()
  const page = await first.newPage()
  await page.goto(`${P}/moment`)
  await page.getByTestId('post-1.2').click()
  await page.getByRole('button', { name: 'Skriv kommentar' }).click()
  await page.getByLabel('Kommentar', { exact: true }).fill(text)
  await page.getByRole('button', { name: 'Spara' }).click()
  await expect(page.getByTestId('note-1.2')).toContainText(text)
  await expect(page.getByTestId('note-by-1.2')).toHaveText(EMAIL)
  await expect(page.getByTestId('save-status')).toHaveText('Sparat')
  await page.getByTestId('post-1.2').click()
  await expect(page.getByTestId('note-row-1.2')).toHaveText(text)
  await page.reload()
  await expect(page.getByTestId('note-row-1.2')).toHaveText(text)
  await first.close()

  // a browser with nothing stored: the comment and who wrote it come from the backend
  const fresh = await browser.newContext()
  const again = await fresh.newPage()
  await again.goto(`${P}/moment?sel=p:1.2`)
  const note = again.getByTestId('note-1.2')
  await expect(note).toContainText(text)
  await expect(again.getByTestId('note-by-1.2')).toHaveText(EMAIL)
  await note.getByRole('button', { name: 'Ändra' }).click()
  await again.getByLabel('Kommentar', { exact: true }).fill(changed)
  await again.getByRole('button', { name: 'Spara' }).click()
  await expect(note).toContainText(changed)
  await note.getByRole('button', { name: 'Ta bort' }).click()
  await expect(again.getByRole('button', { name: 'Skriv kommentar' })).toBeVisible()
  await expect(again.getByTestId('save-status')).toHaveText('Sparat')
  await again.reload()
  await expect(again.getByRole('button', { name: 'Skriv kommentar' })).toBeVisible()
  await expect(note).toHaveCount(0)

  const log = (await (await again.request.get('/api/changes?slug=brf-lonnen')).text()).split('\n').filter(Boolean).map((l) => JSON.parse(l))
  const notes = log.filter((c) => c.kind === 'note')
  expect(notes.map((c) => [c.key, c.value, c.who])).toEqual([['1.2', text, EMAIL], ['1.2', changed, EMAIL], ['1.2', null, EMAIL]])
  expect(notes[0].post).toEqual(expect.objectContaining({ nr: '1.2', name: 'Kabel till laddbox' }))
  await fresh.close()
})
