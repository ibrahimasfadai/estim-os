// A tender dropped in the app is read by the real API and pipeline, asking the stand-in AI gateway (tests/standin.py),
// which each test tells what to hold or refuse. The tender in tender/Brf Lönnen is invented: a description, a
// drawing in a format that is not read, and a copy of the description in a folder whose name is too long for a phone's
// line. The project brf-lonnen exists, so each upload is made brf-lonnen-2, -3 ... by the app.
import { test, expect, type Page } from '@playwright/test'
import { chmodSync, readdirSync, readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { GATEWAY } from './env'

const TENDER = fileURLToPath(new URL('./tender/Brf Lönnen', import.meta.url))
const standin = (what: object) => fetch(`${GATEWAY}/standin`, { method: 'POST', body: JSON.stringify(what) })
const now = (page: Page) => page.getByTestId('reading-now')
/** systemctl stop with KillMode=process, as deploy/machine.sh stops the server: the server's process, not the reading's */
const stopServer = () => process.kill(Number(readFileSync(join(process.env.ESTIM_LIVE_STATE!, 'api.pid'), 'utf8')), 'SIGTERM')

/** Choose files on Nytt projekt as the estimator does: the card opens the folder picker, "en zip" the files picker. */
async function choose(page: Page, button: string, files: string | string[]) {
  const chooser = page.waitForEvent('filechooser')
  await page.getByRole('button', { name: button }).click()
  await (await chooser).setFiles(files)
}

/** Choose the tender folder on Nytt projekt; the project opens within two seconds. Its slug. */
async function drop(page: Page): Promise<string> {
  await page.goto('/nytt')
  const t0 = Date.now()
  await choose(page, 'Släpp förfrågningsunderlaget här', TENDER)
  await expect(page).toHaveURL(/\/p\/brf-lonnen-\d+\/oversikt$/, { timeout: 2_000 })
  await expect(page.getByTestId('reading')).toBeVisible({ timeout: 2_000 - (Date.now() - t0) })
  return /\/p\/([^/]+)\//.exec(page.url())![1]
}

async function noProgress(page: Page) {
  const text = await page.locator('body').innerText()
  expect(text).not.toContain('%')
  for (const s of ['kvar', 'minuter', 'sekunder']) expect(text, s).not.toContain(s)
}

test.afterEach(async () => { await standin({}) })

test('a dropped tender opens at once, says what is read and what is done, keeps its reading through a reload and ends on the result', async ({ page }) => {
  // a project being read has no result: nothing on its screens asks the API for one
  const refused: string[] = []
  page.on('response', (r) => { if (r.status() >= 400) refused.push(`${r.status()} ${r.request().method()} ${r.url()}`) })
  await standin({ hold: ['frame'] })
  const slug = await drop(page)
  await expect(now(page)).toHaveText('Lägger upp kalkylens poster', { timeout: 20_000 })
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Brf Lönnen')
  const record = page.getByTestId('reading-record')
  await expect(record).toContainText('Listade 0 krav i underlaget')
  await expect(record).toContainText('Gick igenom 3 filer och läste in 2 sidor')
  const check = page.getByTestId('file-check')
  await expect(check).toContainText('3 filer, 2 sidor · 1 läses inte · 1 dubblett')
  await expect(check.getByTestId('file-row').first()).toHaveText('Plan garage.dwgRitningen är i DWG, som inte läses. Be beställaren om den som PDF.')
  await expect(check).toContainText('Samma fil som Beskrivning.pdf')
  await expect(page.getByTestId('reading-cancel')).toHaveText('Avbryt läsningen')
  await noProgress(page)

  await page.reload()
  await expect(page).toHaveURL(new RegExp(`/p/${slug}/oversikt$`))
  await expect(now(page)).toHaveText('Lägger upp kalkylens poster')
  await expect(page.getByTestId('reading-record')).toContainText('Listade 0 krav i underlaget')

  // closed and come back: the list has it as being read, with a mark for each fact not yet read, and opens its wait screen
  await page.goto('/projekt')
  await expect(page.getByTestId(`list-row-${slug}`)).toHaveText(/^Brf Lönnen\[ADRESS\]\[KUND\]Läses–\[DATUM\]/)
  await page.getByTestId(`list-row-${slug}`).click()
  await expect(now(page)).toHaveText('Lägger upp kalkylens poster')

  await standin({ go: true })
  await expect(page.getByTestId('ov-total')).toBeVisible({ timeout: 30_000 })
  await expect(page.getByTestId('reading')).toHaveCount(0)
  expect(refused).toEqual([])
})

test('the wait screen says what each step found as the record grows, and how long the step under way has run by the server\'s clock', async ({ page }) => {
  // the estimator's clock is five minutes slow, and moves on
  await page.clock.install({ time: Date.now() - 5 * 60_000 })
  const posts = (sec: string, names: string[]) => ({ posts: names.map((name, i) => ({ nr: `${sec}.${i + 1}`, sec, name, q: 4, unit: 'st', t: 0.5, lvl: 'A', refs: [], basis: 'Erfarenhet' })) })
  const answer = {
    'list-1': { krav: [...['Belysning i trapphusen', 'Uttag i förråden', 'Laddplatser i garaget'].map((text) => ({ text, cat: 'arbete', refs: [] })),
      { text: 'Garantitiden är fem år', cat: 'villkor', refs: [] }] },
    frame: {
      sections: [{ k: '1', name: 'Belysning' }, { k: '2', name: 'Kraft' }],
      outline: [{ nr: '1.1', sec: '1', name: 'Trapphusarmatur', krav: ['K1'] }, { nr: '2.1', sec: '2', name: 'Vägguttag', krav: ['K2'] }, { nr: '2.2', sec: '2', name: 'Laddbox', krav: ['K3'] }],
    },
    'posts-1': posts('1', ['Trapphusarmatur']),
    'posts-2': posts('2', ['Vägguttag', 'Laddbox']),
  }
  await standin({ hold: ['posts-2'], answer })
  await drop(page)
  await expect(now(page)).toHaveText('Skriver posterna, 2 avsnitt samtidigt', { timeout: 20_000 })
  const record = page.getByTestId('reading-record')
  await expect(record).toContainText('Listade 4 krav i underlaget')
  await expect(record).toContainText('Lade upp 2 avsnitt med 3 poster')
  const side = page.getByTestId('reading-side').locator('li')
  // the sections start side by side, in either order
  await expect(side.filter({ hasText: 'Skrev 1 post i avsnittet Belysning' })).toHaveAttribute('data-state', 'done')
  await expect(side.filter({ hasText: 'Skriver posterna i avsnittet Kraft' })).toHaveAttribute('data-state', 'active')
  // the clock of the step under way moves each second, and the screen says no time left
  const clock = page.getByTestId('reading-elapsed')
  await expect(clock).toHaveText(/^0:\d\d$/)
  const first = await clock.textContent()
  await expect(clock).not.toHaveText(first!, { timeout: 3_000 })
  // answers that take turns being slow move it on, never back
  let asked = 0
  await page.route('**/api/projects/*/runs/*', async (route) => {
    const r = await route.fetch()
    if (asked++ % 2) await new Promise((ok) => setTimeout(ok, 900))
    await route.fulfill({ response: r })
  })
  // as text, m:ss sorts as time does under ten minutes
  const seen: string[] = []
  for (const t0 = Date.now(); Date.now() - t0 < 5_000; await page.waitForTimeout(40)) seen.push((await clock.textContent())!)
  expect(seen.filter((s, i) => s < seen[i - 1])).toEqual([])
  await page.unrouteAll({ behavior: 'wait' })
  await noProgress(page)
  await page.screenshot({ path: test.info().outputPath('sections-1440.png'), animations: 'disabled' })

  const flag = { id: 'F1', kind: 'saknas', title: 'Ritning över garaget saknas', desc: 'Planen är i DWG.', refs: [], posts: [] }
  const field = { section: 'Anbud', label: 'Anbudssumma', kind: 'price', unit: 'kr', refs: [], answer: null }
  await standin({ hold: ['antal'], answer: { ...answer, 'review-a': { flags: [flag] }, 'docs-1': { docs: [{ id: 'D1', name: 'Beskrivning', pages: [] }], form: [field] } } })
  await expect(now(page)).toHaveText('Granskar kalkylen och läser resten av underlaget, 4 delar samtidigt', { timeout: 20_000 })
  await expect(record).toContainText('Skrev 3 poster i 2 avsnitt samtidigt')
  for (const text of ['Skrev 1 notering om saknade handlingar och motsägelser', 'Sammanfattade sidorna i 1 handling och läste 1 fält i anbudsformuläret']) await expect(side.filter({ hasText: text })).toHaveAttribute('data-state', 'done')
  await expect(side.filter({ hasText: 'Räknar antalen kalkylen vilar på' })).toHaveAttribute('data-state', 'active')
  await expect(clock).toBeVisible()
  await page.setViewportSize({ width: 390, height: 844 })
  await page.screenshot({ path: test.info().outputPath('last-390.png'), fullPage: true, animations: 'disabled' })
  await page.setViewportSize({ width: 1440, height: 900 })

  await standin({ go: true })
  await expect(page.getByTestId('ov-total')).toBeVisible({ timeout: 30_000 })
})

test('files chosen one by one make a new project, which is read to the result', async ({ page }) => {
  await standin({ hold: ['frame'] })
  await page.goto('/nytt')
  await choose(page, 'en zip', [join(TENDER, 'Beskrivning.pdf'), join(TENDER, 'Plan garage.dwg')])
  await expect(page).toHaveURL(/\/p\/nytt-projekt[^/]*\/oversikt$/, { timeout: 2_000 })
  await expect(page.getByTestId('file-check')).toContainText('2 filer, 2 sidor · 1 läses inte', { timeout: 20_000 })
  await standin({ go: true })
  await expect(page.getByTestId('ov-total')).toBeVisible({ timeout: 30_000 })
})

test('a tender dropped on Start opens as a new project, and Start then leads back to it', async ({ page }) => {
  await standin({ hold: ['frame'] })
  await page.goto('/')
  await choose(page, 'Välj mapp', TENDER)
  await expect(page).toHaveURL(/\/p\/brf-lonnen-\d+\/oversikt$/, { timeout: 2_000 })
  const at = page.url()
  await expect(now(page)).toHaveText('Lägger upp kalkylens poster', { timeout: 20_000 })
  await page.goBack()
  await expect(page).toHaveURL(/:\d+\/$/)
  await expect(page.getByTestId('continue')).toHaveText('Brf Lönnen · Läser →')
  await page.getByTestId('continue').click()
  await expect(page).toHaveURL(at)
})

test('a reading goes on while a deploy stops and starts the server, its screen says the same step throughout, and it ends on the result', async ({ page }) => {
  await standin({ hold: ['frame'] })
  await drop(page)
  await expect(now(page)).toHaveText('Lägger upp kalkylens poster', { timeout: 20_000 })
  const note = await page.getByTestId('reading-note').textContent()
  const asked = (r: { url: () => string }) => r.url().includes('/runs/') && r.url().includes('?preview=')
  const away = page.waitForEvent('requestfailed', asked)
  stopServer()
  await away
  await expect(now(page)).toHaveText('Lägger upp kalkylens poster')
  await page.waitForResponse((r) => asked(r) && r.ok(), { timeout: 15_000 })
  await expect(page.getByTestId('reading-note')).toHaveText(note!)
  await expect(now(page)).toHaveText('Lägger upp kalkylens poster')
  await expect(page.getByTestId('reading-cancel')).toBeVisible()

  await standin({ go: true })
  await expect(page.getByTestId('ov-total')).toBeVisible({ timeout: 30_000 })
  await expect(page.getByTestId('reading')).toHaveCount(0)
})

test('an upload whose answer is lost as a deploy stops the server is read under its name, and its screen follows the reading once it begins', async ({ page }) => {
  await standin({ hold: ['frame'] })
  // the server starts the reading and stops before its answer reaches the browser
  await page.route('**/api/projects/*?name=*', async (route) => {
    await route.fetch()
    stopServer()
    await route.abort('connectionreset')
  })
  // and is back before the reading holds its lock: twice no process reads it, and it has no event
  let unbegun = 2
  await page.route('**/api/projects/*/runs/*', async (route) => {
    const r = await route.fetch().catch(() => null)
    if (!r) return route.abort()
    const s = await r.json()
    await route.fulfill({ response: r, json: unbegun-- > 0 ? { ...s, running: false, events: [] } : s })
  })
  const slug = await drop(page)
  await expect(now(page)).toHaveText('Lägger upp kalkylens poster', { timeout: 20_000 })
  expect(page.url()).toContain(`/p/${slug}/`)

  await standin({ go: true })
  await expect(page.getByTestId('ov-total')).toBeVisible({ timeout: 30_000 })
})

test('a name taken a moment ago is passed by, and a reading cancelled from the screen continues from it to the result', async ({ page }) => {
  // another tab took the first free slug after this one read the list: the API answers 409 and the app takes the next
  let taken = ''
  await page.route('**/api/projects/*?name=*', (route) => {
    if (taken) return route.continue()
    taken = new URL(route.request().url()).pathname.split('/').pop()!
    return route.fulfill({ status: 409, json: { error: 'taken' } })
  })
  await standin({ hold: ['frame'] })
  await drop(page)
  await expect(now(page)).toHaveText('Lägger upp kalkylens poster', { timeout: 20_000 })
  const slug = /\/p\/([^/]+)\//.exec(page.url())![1]
  expect(taken).toMatch(/^brf-lonnen-\d+$/)
  expect(slug).not.toBe(taken)
  await page.getByTestId('reading-cancel').click()
  await expect(now(page)).toHaveText('Läsningen är avbruten')
  await expect(page.getByTestId('reading-note')).toHaveText('Det som redan är läst finns kvar. Du kan fortsätta där den slutade.')
  await expect(page.getByTestId('reading-record')).toContainText('Listade 0 krav i underlaget')
  await expect(page.getByTestId('reading-cancel')).toHaveCount(0)
  await page.goto('/projekt')
  await expect(page.getByTestId(`list-row-${slug}`)).toContainText('Avbruten')
  await page.getByTestId(`list-row-${slug}`).click()

  await standin({})
  await page.getByTestId('reading-retry').click()
  await expect(page.getByTestId('ov-total')).toBeVisible({ timeout: 30_000 })
})

test('an upload whose reading cannot start says so, and is read when sent again under the same name', async ({ page }) => {
  // the API's runs folder takes no new run, as on a full or read-only data disk
  const runs = join(process.env.ESTIM_LIVE_STATE!, 'runs')
  const mode = statSync(runs).mode
  chmodSync(runs, 0o555)
  let slug = ''
  try {
    slug = await drop(page)
    await expect(now(page)).toHaveText('Läsningen kunde inte starta')
    await expect(page.getByTestId('reading-note')).toHaveText('Det beror inte på filerna, och inget är sparat. Försök igen om en stund.')
  } finally {
    chmodSync(runs, mode)
  }
  await page.getByTestId('reading-upload').click()
  await expect(page.getByTestId('ov-total')).toBeVisible({ timeout: 30_000 })
  expect(page.url()).toContain(`/p/${slug}/`)
})

test('a reading continued from its screen that cannot start says it stopped, on its own screen alone, and continues once it can', async ({ page }) => {
  await standin({ hold: ['frame'] })
  // another project, whose reading was cancelled
  const other = await drop(page)
  await expect(now(page)).toHaveText('Lägger upp kalkylens poster', { timeout: 20_000 })
  await page.getByTestId('reading-cancel').click()
  await expect(now(page)).toHaveText('Läsningen är avbruten')
  const slug = await drop(page)
  await expect(now(page)).toHaveText('Lägger upp kalkylens poster', { timeout: 20_000 })
  await page.getByTestId('reading-cancel').click()
  await expect(now(page)).toHaveText('Läsningen är avbruten')
  // the run's log takes no line, as on a read-only data disk, so the API answers the retry 503
  const runs = join(process.env.ESTIM_LIVE_STATE!, 'runs', slug)
  const log = join(runs, readdirSync(runs)[0], 'log.txt')
  chmodSync(log, 0o444)
  try {
    await page.getByTestId('reading-retry').click()
    await expect(now(page)).toHaveText('Läsningen stannade')
    await expect(page.getByTestId('reading-note')).toHaveText('Något gick fel. Det som redan är läst finns kvar, och du kan försöka igen.')
    await expect(page.getByTestId('reading-record')).toContainText('Listade 0 krav i underlaget')
    // the other project, opened from the side, tells its own reading
    await page.getByTestId(`nav-project-${other}`).click()
    await expect(page).toHaveURL(new RegExp(`/p/${other}/oversikt$`))
    await expect(now(page)).toHaveText('Läsningen är avbruten')
    await page.getByTestId(`nav-project-${slug}`).click()
  } finally {
    chmodSync(log, 0o644)
  }
  await standin({})
  await page.getByTestId('reading-retry').click()
  await expect(page.getByTestId('ov-total')).toBeVisible({ timeout: 30_000 })
})

test('a reading the AI gateway stops is paused, and can be continued later', async ({ page }) => {
  await standin({ refuse: ['list-1'] })
  const slug = await drop(page)
  await expect(now(page)).toHaveText('Läsningen är pausad', { timeout: 20_000 })
  await expect(page.getByTestId('reading-note')).toHaveText('Den kan fortsätta senare. Det som redan är läst finns kvar.')
  await expect(page.getByTestId('reading-retry')).toHaveText('Fortsätt läsa')
  await expect(page.getByTestId('file-check')).toContainText('Plan garage.dwg')
  const text = await page.locator('body').innerText()
  for (const s of ['gräns', 'limit', 'kronor', ' kr', 'kostnad', 'AI-', 'Model requests']) expect(text, s).not.toContain(s)
  await page.goto('/projekt')
  await expect(page.getByTestId(`list-row-${slug}`)).toContainText('Pausad')
})

test('a reading Google refuses for the AI gateway\'s account is paused, says the files are not the cause and that the firm is told, on the screen and in the list', async ({ page }) => {
  await standin({ provider: ['list-1'] })
  const slug = await drop(page)
  await expect(now(page)).toHaveText('Läsningen är pausad', { timeout: 20_000 })
  await expect(page.getByTestId('reading-note')).toHaveText('Läsningen ligger nere just nu, och det beror inte på filerna. Allt som redan är läst finns kvar. De som driver Estim har fått veta det. Du kan fortsätta läsa senare.')
  await expect(page.getByTestId('reading-retry')).toHaveText('Fortsätt läsa')
  await expect(page.getByTestId('reading-record')).toContainText('Gick igenom 3 filer och läste in 2 sidor')
  const rows = page.getByTestId('file-check').getByTestId('file-row')
  await expect(rows.first()).toHaveAttribute('data-kind', 'unread')
  // a file that is not read looks like every other file, and nothing on the screen is in the colour of an error
  const looks = await rows.evaluateAll((els) => els.map((el) => {
    const [name, line] = [...el.querySelectorAll(':scope > div > div')].map((x) => getComputedStyle(x))
    return [getComputedStyle(el.querySelector('svg')!).stroke, name.color, name.fontWeight, line.color, line.fontWeight].join()
  }))
  expect(looks).toHaveLength(3)
  expect(new Set(looks).size).toBe(1)
  const red = await page.getByTestId('reading').evaluate((root) => {
    const probe = document.body.appendChild(Object.assign(document.createElement('i'), { style: 'color: var(--danger)' }))
    const danger = getComputedStyle(probe).color
    probe.remove()
    return [root, ...root.querySelectorAll('*')].filter((el) => {
      const c = getComputedStyle(el)
      return [c.color, c.stroke, c.fill, c.backgroundColor, c.borderTopColor].includes(danger)
    }).length
  })
  expect(red).toBe(0)
  const text = await page.locator('body').innerText()
  for (const s of ['Något gick fel', 'tjänsten', '403', 'Google', 'billing', 'PERMISSION', 'projects/']) expect(text, s).not.toContain(s)
  await page.screenshot({ path: test.info().outputPath('paused-1440.png'), fullPage: true, animations: 'disabled' })

  // opened at phone width, each file keeps its whole name on screen
  await page.setViewportSize({ width: 390, height: 844 })
  await page.reload()
  await expect(page.getByTestId('reading-note')).toContainText('det beror inte på filerna')
  await expect(rows.first()).toContainText('Plan garage.dwg')
  expect(await page.getByRole('heading', { level: 1 }).evaluate((h) => h.scrollWidth <= h.clientWidth), 'the project name is cut').toBe(true)
  const cut = await rows.evaluateAll((els) => els.filter((el) => {
    const name = el.querySelector(':scope > div > div')!
    return name.scrollWidth > name.clientWidth || name.getBoundingClientRect().right > window.innerWidth
  }).length)
  expect(cut).toBe(0)
  await page.screenshot({ path: test.info().outputPath('paused-390.png'), fullPage: true, animations: 'disabled' })
  await page.setViewportSize({ width: 1440, height: 900 })

  await page.goto('/projekt')
  await expect(page.getByTestId(`list-row-${slug}`)).toContainText('Läsningen ligger nere')
  await page.screenshot({ path: test.info().outputPath('list-1440.png'), animations: 'disabled' })
})
