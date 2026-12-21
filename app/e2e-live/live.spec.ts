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
  ['moment', (p) => p.getByTestId('mo-total')],
  ['inkop', (p) => p.getByTestId('inkop-list')],
  ['mangder', (p) => p.getByText('Inga mängder')],
  ['anbud', (p) => p.getByTestId('anbud-fragor')],
]
const FALSE = ['Inte i underlaget', 'alla sidor är inlästa', 'Klart att skicka', 'Klar att skicka']
/** On every screen: that a row without a post costs nothing. Most such rows are contract terms, which can cost money. */
const NO_COST = ['utan kostnad', 'utan egen kostnad', 'ingen kostnad']

/** On Leveranskrav: texts that would say the list is complete or covered, or that the tender holds only these rows.
 * The list holds what the reading found, and about one contract term in ten is not on it. */
const COMPLETE = ['Inget saknas', 'Allt är med', 'Allt täcks', 'Alla leveranskrav', 'Alla rader', 'kontroller stämmer', '0 saknas', 'Komplett', 'Klart', 'leveranskrav i underlaget']
const NOTE = 'Listan har det som läsningen hittade i underlaget. Av avtalsvillkoren saknas ungefär vart tionde i listan.'

async function noFalseText(page: Page, where: string) {
  const text = await page.locator('body').innerText()
  for (const s of FALSE) expect(text, `"${s}" on ${where}`).not.toContain(s)
  for (const s of NO_COST) expect(text.toLowerCase(), `"${s}" on ${where}`).not.toContain(s)
  if (!page.url().includes('/krav')) return
  for (const s of COMPLETE) expect(text, `"${s}" on ${where}`).not.toContain(s)
  await expect(page.getByTestId('krav-note'), where).toHaveText(NOTE)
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

  // no system is connected, and a click says so; no logo of theirs is shown
  const apps = dialog.getByTestId('export-app')
  await expect(apps).toHaveText(['Wikells Byggberäkningar', 'Hantverksdata', 'Projektportalen', 'Symbrio'].map((a) => `${a}Inte anslutenAnslut`))
  await expect(apps.getByRole('img')).toHaveCount(0)
  for (const app of ['Wikells Byggberäkningar', 'Symbrio']) {
    await apps.filter({ hasText: app }).getByRole('button', { name: 'Anslut' }).click()
    await expect(toast).toHaveText(`${app} går inte att ansluta än.`)
  }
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

test('a requirement says "Ingen egen post" only when no post is linked', async ({ page }) => {
  await page.goto(`${P}/krav`)
  await expect(page.getByTestId('krav-flt-utan')).toHaveText('Utan post i kalkylen2')
  await expect(page.getByTestId('krav-flt-fraga')).toHaveText('Fråga till beställaren1')
  await expect(page.getByTestId('krav-flt-kalkyl')).toHaveText('Kopplade1')
  await page.getByTestId('krav-flt-all').click()
  await expect(page.getByTestId('krav-K1')).toContainText('Kopplad')
  await expect(page.getByTestId('krav-K2')).toContainText('Fråga till beställaren')
  await expect(page.getByTestId('krav-K2')).toContainText('1.3 Lastbalansering')
  await expect(page.getByTestId('krav-K3')).toContainText('Ingen egen post')
  await expect(page.getByTestId('krav-K4')).toContainText('Ingen egen post')
  for (const row of await page.locator('[data-testid^="krav-K"]').all()) {
    const t = await row.innerText()
    expect(t.includes('Ingen egen post') && t.includes('Finns i'), t).toBe(false)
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

test('after its X the Källpanel opens again on a click on a post, a requirement or a source, and not on a fold', async ({ page }) => {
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
  await page.getByTestId('krav-detail-K2').getByTestId('krav-line-1.3').getByRole('button', { name: 'Beskr. s. 1 · 2' }).click()
  await expect(panel.getByLabel('Beskrivning, sida 1')).toBeVisible()
  await expect.poll(() => darkAt(page, 'Beskrivning, sida 1', SECOND)).toBe(true)
})

test('Översikt counts the pages read and the drawing that was not read, and Underlag names it with what to do', async ({ page }) => {
  await page.goto(`${P}/oversikt`)
  const read = page.getByRole('region', { name: 'Underlaget' })
  await expect(read).toContainText(/1\s*sida läst/) // the number and its unit are apart by a margin, not a space
  await expect(read).toContainText('1 sida utan text')
  // the hours rest on counts, and a drawing that was not read is not in them
  await expect(page.getByTestId('ov-total-unread')).toHaveText('utan 1 ritning som inte kunde läsas')
  await read.getByRole('button', { name: '1 fil inte läst (DWG)' }).click()
  await expect(page).toHaveURL(new RegExp(`${P}/underlag$`))
  const file = page.locator('#ul-unread').getByTestId('ul-unread-file')
  await expect(file).toHaveCount(1)
  await expect(file).toContainText('Plan garage.dwg')
  await expect(file).toContainText('Ritning · DWG läses inte')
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
    await expect(page.getByRole('region', { name: 'Underlaget' }).getByRole('button', { name: '1 fil inte läst (DWG)' })).toBeVisible()
    await page.goto('/p/brf-lonnen-fore/underlag')
    await expect(page.locator('#ul-unread')).toContainText('1 fil')
    await expect(page.getByTestId('ul-unread-row')).toHaveCount(1)
    await expect(page.getByTestId('ul-unread-file')).toHaveCount(0)
  } finally {
    rmSync(join(runs, 'brf-lonnen-fore'), { recursive: true, force: true })
  }
})

test('Underlag lists the unread files, then every page with what it gave', async ({ page }) => {
  await page.goto(`${P}/underlag`)
  const order = page.locator('[data-testid="ul-unread-file"], [data-testid^="ul-doc-"], [data-testid^="ul-page-"]')
  await expect(order.first()).toBeVisible()
  expect(await order.evaluateAll((els) => els.map((e) => (e as HTMLElement).dataset.testid))).toEqual(['ul-unread-file', 'ul-doc-D1', 'ul-page-D1-1', 'ul-page-D1-2'])
  await expect(page.getByTestId('ul-unread-file')).toContainText('Plan garage.dwg')
  const p1 = page.getByTestId('ul-page-D1-1')
  await expect(p1).toContainText('Sex laddplatser i garaget.')
  await expect(p1).toContainText('13 av 14')
  await expect(p1).toContainText('20 citat')
  await expect(p1).toContainText('poster 7 · krav 4 · noteringar 4 · övrigt 5')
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
  await expect(panel).toContainText('Ingen egen post')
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

test('a condition sits apart from work and material and never reads as lacking a post', async ({ page }) => {
  await page.goto(`${P}/krav`)
  await expect(page.getByTestId('krav-flt-utan')).toHaveText('Utan post i kalkylen2')
  await page.getByTestId('krav-flt-all').click()
  const ids = (group: string) => page.getByTestId(`krav-group-${group}`).locator('[data-testid^="krav-K"]').evaluateAll((els) => els.map((e) => (e as HTMLElement).dataset.testid))
  expect(await ids('line')).toEqual(['krav-K1', 'krav-K2', 'krav-K3', 'krav-K4', 'krav-K5'])
  expect(await ids('own')).toEqual(['krav-K6'])
  const k6 = page.getByTestId('krav-K6')
  await expect(k6).toContainText('Villkor')
  await expect(k6).toContainText('Bedöms för sig')
  await expect(k6).not.toContainText('Ingen egen post')
  await k6.click()
  await expect(page.getByTestId('krav-detail-K6')).toContainText('Ingen post tar raden. Raden bedöms för sig.')
  await expect(page.getByTestId('kallpanel')).toContainText('Leveranskrav · Villkor')
  await expect(page.getByTestId('kallpanel')).toContainText('Bedöms för sig')
  await expect(page.getByTestId('kallpanel')).not.toContainText('Ingen egen post')

  await page.goto(`${P}/oversikt`)
  await expect(page.getByRole('region', { name: 'Underlaget' })).toContainText('1bedöms för sig')
})

test('an open row shows each post that takes it, with its hours, and keeps the list', async ({ page }) => {
  await page.goto(`${P}/krav`)
  await page.getByTestId('krav-flt-all').click()
  await page.getByTestId('krav-K2').click()
  const line = page.getByTestId('krav-detail-K2').getByTestId('krav-line-1.3')
  await expect(line).toContainText('Lastbalansering')
  await expect(line).toContainText('1 st × 4 h = 4 h · Mängd antagen')
  await expect(page.locator('[data-testid^="krav-K"]')).toHaveCount(6)
  // the post's second source, not the row's own quote, opens in the Källpanel: its line gets a dark box
  await expect(page.getByTestId('kallpanel').getByLabel('Beskrivning, sida 1')).toBeVisible()
  expect(await darkAt(page, 'Beskrivning, sida 1', SECOND)).toBe(false)
  await line.getByRole('button', { name: 'Beskr. s. 1 · 2' }).click()
  await expect.poll(() => darkAt(page, 'Beskrivning, sida 1', SECOND)).toBe(true)
  await expect(page).toHaveURL(/sel=k%3AK2|sel=k:K2/)
})

test('the hours say how much rests on assumed quantities and lead to those posts; a result with none says nothing', async ({ page }) => {
  await page.goto(`${P}/oversikt`)
  const assumed = page.getByRole('region', { name: 'Timmar' }).getByTestId('ov-assumed')
  await expect(assumed).toHaveText('53 % av timmarna bygger på antagna mängder · 2 poster→')
  await assumed.click()
  await expect(page).toHaveURL(new RegExp(`${P}/moment\\?mangd=antagen$`))
  const only = page.getByTestId('mo-assumed')
  await expect(only).toHaveAttribute('aria-pressed', 'true')
  await expect(only).toHaveText('Antagna mängder 2')
  for (const nr of ['1.2', '1.3']) await expect(page.getByTestId(`post-${nr}`), nr).toBeVisible()
  for (const nr of ['1.1', '1.4', '1.5', '1.6', '1.7']) await expect(page.getByTestId(`post-${nr}`), nr).toHaveCount(0)
  await only.click()
  await expect(page).toHaveURL(new RegExp(`${P}/moment$`))
  await expect(only).toHaveAttribute('aria-pressed', 'false')
  await expect(page.getByTestId('post-1.1')).toBeVisible()

  // every quantity of this result is stated
  await page.goto('/p/kv-asken/oversikt')
  await expect(page.getByTestId('ov-total')).toBeVisible()
  await expect(page.getByTestId('ov-assumed')).toHaveCount(0)
  await expect(page.locator('main')).not.toContainText('antagna mängder')
  await page.goto('/p/kv-asken/moment')
  await expect(page.getByTestId('post-1.1')).toBeVisible()
  await expect(page.getByTestId('mo-assumed')).toHaveCount(0)
})

test('every hours total names the post it leaves out', async ({ page }) => {
  const note = 'utan 1 post med okänd mängd'
  await page.goto(`${P}/oversikt`)
  const hours = page.getByRole('region', { name: 'Timmar' })
  await expect(hours.getByTestId('ov-total')).toHaveText('30h')
  await expect(hours).toContainText('53 % av timmarna bygger på antagna mängder')
  await expect(hours).toContainText(note)
  const time = page.getByRole('region', { name: 'Tid, underlag och utskick' })
  await expect(time).toContainText('30 h')
  await expect(time).toContainText(note)
  await expect(page.getByTestId('save-status')).not.toContainText('Sparat')

  await page.goto(`${P}/moment`)
  await expect(page.getByTestId('mo-total')).toContainText('30 h')
  await expect(page.getByTestId('mo-total')).toContainText(note)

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

  test('two sources of one line on one page are one chip in the panel and one name on the Moment row', async ({ page }) => {
    const panel = await open(page)
    const chips = panel.getByRole('button', { name: /^Beskr\. s\. 1/ })
    await expect(chips).toHaveText(['Beskr. s. 1'])
    await expect(chips).toHaveAttribute('aria-pressed', 'true')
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
      const links = row.getByTestId('inkop-src').getByRole('button')
      await expect(links, p.id).toHaveCount(p.refs.length)
      for (const [i, r] of p.refs.entries()) {
        await links.nth(i).click()
        const sheet = `${docs.find((d) => d.id === r.d)!.name}, sida ${r.p}`
        await expect(panel.getByLabel(sheet), `${p.id} source ${i + 1}`).toBeVisible()
        await expect.poll(() => darkAt(page, sheet, lineOf(r)), `${p.id} source ${i + 1} on its line`).toBe(true)
        await expect(panel).toContainText(p.name)
      }
    }
    await expect(page.getByTestId('inkop-P2')).toContainText('Mängd antagen')
    // a code shows only where a quote of the product prints it: in the row, on the page and on the card
    await expect(page.getByTestId('inkop-P1')).toContainText('Home 11')
    await expect(page.getByTestId('inkop-P3')).not.toContainText('JFB typ B')
    for (const [id, tag, onCard] of [['P1', 'Home 11', 1], ['P3', 'Träff', 0]] as const) {
      const { name, code } = products.find((p) => p.id === id) as Product
      await page.getByTestId(`inkop-${id}`).getByTestId('inkop-src').getByRole('button').first().click()
      await expect(panel.getByTestId('source-page').locator(`[data-focus="true"][aria-label="${tag === 'Träff' ? 'Sökträff' : name}"]`).first(), `${id} tag on the page`).toHaveText(tag)
      const card = panel.locator('.card').filter({ has: page.getByText(name, { exact: true }) })
      await expect(card, `${id} card`).toHaveCount(1)
      await expect(card.getByText(code, { exact: true }), `${id} code on the card`).toHaveCount(onCard)
    }
    await expect(page.getByTestId('inkop-P4')).toContainText('Ingen källa, egen bedömning')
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
  await expect(page.getByTestId('mo-total')).toContainText('30 h')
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
  await expect(page.getByTestId('mo-total')).toContainText('33 h')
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
  await expect(again.getByTestId('mo-total')).toContainText('33 h')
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

  const log = (await (await page.request.get('/api/changes')).text()).split('\n').filter(Boolean).map((l) => JSON.parse(l))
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


// After the edit and "Något saknas" tests, which expect the log to hold only their changes.
test('a row is signed "Stämmer", another "Stämmer inte" with what is missing, and both survive cleared browser storage', async ({ browser }) => {
  const first = await browser.newContext()
  const page = await first.newPage()
  await page.goto(`${P}/krav`)
  await page.getByTestId('krav-flt-all').click()
  const count = page.getByTestId('krav-signed')
  await expect(count).toHaveText('Signerade 0 av 6 rader')

  await page.getByTestId('krav-K1').click()
  const k1 = page.getByTestId('krav-detail-K1')
  await expect(k1.getByTestId('krav-line-1.1')).toContainText('6 st × 2 h = 12 h') // the time the edit test set
  await k1.getByRole('button', { name: 'Stämmer', exact: true }).click()
  await expect(page.getByTestId('signoff-K1')).toContainText('Stämmer')
  await page.getByTestId('krav-K3').click()
  const k3 = page.getByTestId('krav-detail-K3')
  await expect(k3).toContainText('Ingen post i kalkylen tar raden.')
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

  // a row marked wrong is listed with the estimator's other reports of what is missing
  await again.goto(`${P}/underlag`)
  await expect(again.getByTestId('missing-krav-K3')).toContainText('Skyltning av de sex platserna')
  await expect(again.getByTestId('missing-krav-K3')).toContainText('Laddplatserna skyltas enligt beställarens anvisning.')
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
