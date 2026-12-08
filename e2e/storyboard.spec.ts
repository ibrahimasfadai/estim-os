/**
 * The demo storyboard (docs/research/storyboard-and-content.md §1) as one end-to-end run at 1440×900, DPR 2.
 * Screenshots: e2e/out/NN-name.png · video: e2e/out/video/storyboard.webm · downloads: e2e/out/downloads/
 * Fails on console errors, page errors, failed requests and 4xx/5xx responses (favicon ignored),
 * visible forbidden words, horizontal overflow, and missing downloads.
 */
import { test, expect, type Browser, type BrowserContext, type Download, type Locator, type Page } from '@playwright/test'
import { existsSync, mkdirSync, readdirSync, readFileSync, rmSync, statSync } from 'node:fs'
import { join, relative } from 'node:path'
import { spawnSync } from 'node:child_process'
import { BASE_URL, DPR, KOLVEN_FOLDER, OUT, VIEWPORT } from './env'

const SHOTS = OUT
const VIDEO = join(OUT, 'video')
const DOWNLOADS = join(OUT, 'downloads')
const PACE = Number(process.env.E2E_PACE ?? 0)

// Visible text that must never appear (hard product rules). Real names are checked too.
const FORBIDDEN: [string, RegExp][] = [
  ['prototyp', /prototyp/i], ['exempel', /exempel(?!data)/i], ['demo', /(?<![\p{L}\p{N}_.-])demo(?![\p{L}\p{N}_-])/iu],
  ['kommer snart', /kommer\s+snart/i], ['placeholder', /placeholder/i], ['lorem', /lorem/i], ['TODO', /\bTODO\b/],
  ['Volt', /(?<!\d\s?)\bvolt\b/i], ['Wikells', /(?<!projektet i )wikells?(?![a-zåäö])(?!\s+Byggberäkningar)/i], ['konstruktörsofferten', /offert(?:en)? från (?:el)?konstruktör|konstruktörens offert/i],
  ['Bilia', /(?<!\p{L})bilia/iu], ['Södertälje', /södertälje/i], ['Släpvagnen', /släpvagnen/i], ['Baggen', /(?<!\p{L})baggen/iu],
  ['Karolinagården', /karolinagården/i], ['Teoge', /teoge/i],
  ['[PLATSHÅLLARE]', /\[(?:[A-ZÅÄÖ]{3,}(?:[ ._/-]?[A-ZÅÄÖ0-9]+)*|Ange[^\]]*)\]/u],
  ['NaN', /\bNaN\b/], ['undefined', /\bundefined\b/], ['null', /(?<![\p{L}])null(?![\p{L}])/u], ['[object', /\[object /],
]

test.describe.configure({ mode: 'serial' })

test('storyboard: Kolven, Ekorren, Fågeln', async ({ browser }, info) => {
  test.setTimeout(12 * 60_000 + 40 * Number(process.env.E2E_PACE ?? 0))
  for (const d of [SHOTS, VIDEO, DOWNLOADS]) mkdirSync(d, { recursive: true })
  for (const f of readdirSync(SHOTS)) if (/^\d\d-.*\.png$/.test(f)) rmSync(join(SHOTS, f))
  for (const f of readdirSync(DOWNLOADS)) rmSync(join(DOWNLOADS, f))
  for (const f of readdirSync(VIDEO)) if (f.endsWith('.webm')) rmSync(join(VIDEO, f))
  expect(existsSync(KOLVEN_FOLDER), `drop folder missing: ${KOLVEN_FOLDER} (pipeline/engine/dropfolders.py)`).toBe(true)

  const { context, page } = await open(browser)
  context.setDefaultTimeout(20_000)
  context.setDefaultNavigationTimeout(45_000)
  const problems: string[] = []
  const failed: string[] = []
  let loggedIn = !process.env.E2E_URL
  page.on('console', (m) => {
    if (m.type() === 'error') problems.push(`console: ${m.text()}`)
    else if (m.type() === 'warning' && /export failed/i.test(m.text())) problems.push(`console: ${m.text()}`)
  })
  page.on('pageerror', (e) => problems.push(`pageerror: ${e.message}`))
  page.on('response', (r) => {
    const u = r.url()
    if (r.status() >= 400 && loggedIn && !/favicon/.test(u)) problems.push(`HTTP ${r.status()}: ${u.replace(BASE_URL, '')}`)
  })
  page.on('requestfailed', (r) => {
    const f = r.failure()?.errorText ?? ''
    if (!/ERR_ABORTED|NS_BINDING_ABORTED|cancelled/i.test(f) && !/favicon/.test(r.url())) problems.push(`request failed: ${f} ${r.url().replace(BASE_URL, '')}`)
  })

  let n = 0
  const shot = async (name: string) => {
    await settle(page)
    const file = join(SHOTS, `${String(++n).padStart(2, '0')}-${name}.png`)
    await page.screenshot({ path: file })
    await info.attach(name, { path: file, contentType: 'image/png' })
    await checkScreen(page, name)
    if (PACE) await page.waitForTimeout(PACE) // E2E_PACE=ms holds each beat, for the backup video
  }
  const tid = (id: string) => visible(page.getByTestId(id))
  const click = async (id: string) => { const l = tid(id); await l.scrollIntoViewIfNeeded(); await l.click() }
  /** A storyboard beat. Hard beats stop the run; soft beats record the failure, screenshot it and go on. */
  const beat = async (name: string, fn: () => Promise<void>, hard = false) => {
    try {
      await test.step(name, fn)
    } catch (e) {
      const msg = (e as Error).message.split('\n')[0]
      failed.push(`${name}: ${msg}`)
      await shot(`${name}-FEL`).catch(() => {})
      if (hard) throw e
    }
  }

  // ---- 0:00 Hem (reset: Kolven unread, Ekorren and Fågeln read)
  await beat('hem', async () => {
    await page.goto('/?reset=1')
    if (await loginIfNeeded(page)) await page.goto('/?reset=1')
    loggedIn = true
    await expect(tid('drop-zone')).toBeVisible()
    await expect(tid('nav-project-ekorren')).toBeVisible()
    await expect(tid('nav-project-fageln')).toBeVisible()
    await expect(page.getByTestId('nav-project-kolven')).toHaveCount(0)
    await shot('hem')
  }, true)

  // ---- 0:10 Koncernöversikt
  await beat('koncern', async () => {
    await click('nav-koncern')
    await expect(tid('group')).toBeVisible()
    await shot('koncernoversikt')
    await click('nav-new')
    await expect(tid('drop-zone')).toBeVisible()
  })

  // ---- 0:20 Attach the folder "Bilhallen Kv. Kolven" and write the job
  await beat('underlag-bifogat', async () => {
    await dropFolder(page, KOLVEN_FOLDER)
    await expect(page.locator('[data-testid="drop-zone"]')).toContainText('Bilhallen Kv. Kolven', { timeout: 20_000 })
    await tid('home-prompt').fill('Räkna el i Bilhallen Kv. Kolven, vi är UE. Vi har 4 montörer från mars.')
    await shot('underlag-bifogat')
  }, true)

  // ---- 0:35 Reading animation, 0:50 Stämmer uppgifterna?
  await beat('lasning', async () => {
    await click('home-send')
    await expect(tid('reading')).toBeVisible()
    await expect.soft(tid('prompt-bubble')).toContainText('Bilhallen Kv. Kolven')
    await page.waitForTimeout(4_000)
    await shot('laser-underlaget')
    await expect(tid('confirm-open')).toBeVisible({ timeout: 90_000 })
    await expect.soft(page.getByText('Stämmer uppgifterna?')).toBeVisible()
    await shot('stammer-uppgifterna')
  }, true)

  // ---- 1:10 Översikt
  await beat('kolven-oversikt', async () => {
    await click('confirm-open')
    await expect(page).toHaveURL(/\/p\/kolven\/oversikt/)
    await expect(tid('ov-total')).toBeVisible({ timeout: 30_000 })
    await expect.soft(tid('ov-total')).toContainText(/4\s?34[1-5]/) // 4 343 ± 2
    await shot('kolven-oversikt')
  }, true)

  // ---- 1:40 Moment, post 6.1, 1:55 Visa på ritningen
  await beat('kolven-post-6.1', async () => {
    await click('ptab-moment')
    await expect(page).toHaveURL(/\/p\/kolven\/moment/)
    await click('post-6.1')
    await expect.soft(page.getByTestId('kallpanel').first()).toBeVisible()
    await expect.soft(page.locator('body')).toContainText(/825/)
    await shot('kolven-post-6.1')
  })
  await beat('kolven-ritning', async () => {
    await click('show-on-drawing')
    await expect(tid('dz-viewer')).toBeVisible({ timeout: 20_000 })
    await page.waitForTimeout(2_500) // tiles
    await shot('kolven-ritning-e-63f-01-1100')
  })

  // ---- 2:10 Preset Serviceverkstad, 2:30 6.2 then 6.1
  await beat('kolven-serviceverkstad', async () => {
    await click('dz-preset-serviceverkstad')
    await page.waitForTimeout(2_500)
    await shot('kolven-serviceverkstad')
  })
  await beat('kolven-post-6.2', async () => {
    await click('post-6.2')
    await page.waitForTimeout(1_500)
    await shot('kolven-post-6.2')
    await click('post-6.1')
    await page.waitForTimeout(1_500)
    if (await page.getByTestId('dz-fit').filter({ visible: true }).count()) { await click('dz-fit'); await page.waitForTimeout(1_200) }
    await shot('kolven-post-6.1-ritning')
  })

  // ---- Inköpslista
  await beat('kolven-inkop', async () => {
    await click('ptab-inkop')
    await expect(page).toHaveURL(/\/p\/kolven\/inkop/)
    await expect(tid('inkop-bel')).toBeVisible()
    await shot('kolven-inkopslista')
  })

  // ---- 5:35 Anbud: the client's form, type the riktpris per area; 6:25 exports
  await beat('kolven-anbud', async () => {
    await click('ptab-anbud')
    await expect(page).toHaveURL(/\/p\/kolven\/anbud/)
    await shot('kolven-anbud')
    const typed = await fillPrices(page, 7, /Riktpris/)
    expect.soft(typed, 'no editable price fields (anbud-field-*) found').toBeGreaterThan(0)
    await shot('kolven-anbud-ifyllt')
  })
  await beat('kolven-export-xlsx-form', () => exportFile(page, 'xlsx-form', /\.xlsx$/i, shot))
  await beat('kolven-exportera', async () => {
    await exportFile(page, 'xlsx', /\.xlsx$/i, shot)
    await expect.soft(tid('export-dialog')).toContainText('Nedladdad')
    const wik = tid('export-app-wik')
    await wik.getByRole('button').click()
    await expect.soft(wik).toContainText('Ansluten')
    await wik.getByRole('button').click()
    await expect.soft(wik).toContainText('Skickad')
    await shot('kolven-exportera')
    await page.keyboard.press('Escape')
    await expect(page.getByTestId('export-dialog')).toHaveCount(0)
  })

  // ---- 6:50 Kv. Ekorren: seriefaktor live
  await beat('ekorren-oversikt', async () => {
    await click('nav-project-ekorren')
    await expect(page).toHaveURL(/\/p\/ekorren\//)
    await expect(tid('ov-total')).toBeVisible({ timeout: 30_000 })
    await shot('ekorren-oversikt')
  })
  await beat('ekorren-krav-mot-kalkylen', async () => {
    await click('ptab-krav')
    await expect(tid('krav-mot')).toContainText('Stämmer')
    await shot('ekorren-krav-mot-kalkylen')
  })
  await beat('ekorren-andra-kalkylen', async () => {
    await click('ptab-oversikt')
    await tid('ask-input').fill('räkna med 8 montörer')
    await tid('ask-input').press('Enter')
    await expect(tid('ov-mont')).toContainText('8 montörer')
    await expect.soft(tid('toast')).toContainText('Räknat med 8 montörer')
    await shot('ekorren-andra-kalkylen')
  })
  await beat('ekorren-seriefaktor', async () => {
    await click('ptab-moment')
    await expect(page).toHaveURL(/\/p\/ekorren\/moment/)
    await shot('ekorren-moment')
    const changed = await changeSeriefaktor(page)
    expect.soft(changed, 'seriefaktor rate-<nr> could not be changed').toBe(true)
    await shot('ekorren-seriefaktor-andrad')
  })
  await beat('ekorren-anbud', async () => {
    await click('ptab-anbud')
    await expect(page).toHaveURL(/\/p\/ekorren\/anbud/)
    await shot('ekorren-anbud')
  })

  // ---- 11:00 BRF Fågeln
  await beat('fageln-oversikt', async () => {
    await click('nav-project-fageln')
    await expect(page).toHaveURL(/\/p\/fageln\//)
    await expect(tid('ov-total')).toBeVisible({ timeout: 30_000 })
    await expect.soft(tid('ov-total')).toContainText(/67,7/)
    await shot('fageln-oversikt')
  })
  await beat('fageln-offert', async () => {
    await click('ptab-anbud')
    await expect(page).toHaveURL(/\/p\/fageln\/anbud/)
    await shot('fageln-offert')
    await fillPrices(page, 1)
  })

  // ---- 13:10 Aktiva projekt
  await beat('aktiva-projekt', async () => {
    await click('nav-projekt')
    await expect(page).toHaveURL(/\/projekt/)
    for (const id of ['kolven', 'ekorren', 'fageln']) await expect.soft(page.getByTestId(`list-row-${id}`)).toBeVisible()
    await shot('aktiva-projekt')
  })

  // ---- finish: video, failed beats, console/network problems
  const video = page.video()
  await context.close()
  if (video) { await video.saveAs(join(VIDEO, 'storyboard.webm')); await video.delete() }
  expect(failed, `failed beats:\n${failed.join('\n')}`).toEqual([])
  expect(problems, `console/network problems:\n${problems.join('\n')}`).toEqual([])
})

/* ------------------------------------------------------------------ helpers */

async function open(browser: Browser): Promise<{ context: BrowserContext; page: Page }> {
  const context = await browser.newContext({
    baseURL: BASE_URL, viewport: VIEWPORT, deviceScaleFactor: DPR, locale: 'sv-SE', timezoneId: 'Europe/Stockholm',
    acceptDownloads: true, recordVideo: { dir: VIDEO, size: VIEWPORT },
  })
  return { context, page: await context.newPage() }
}

/** First visible element with this test id (tabs exist in both the sidebar and the tab bar). */
const visible = (l: Locator) => l.filter({ visible: true }).first()

/** The password gate (middleware.ts) on deployed URLs. */
async function loginIfNeeded(page: Page): Promise<boolean> {
  const pw = page.locator('input[type="password"]')
  const gate = await Promise.race([
    pw.first().waitFor({ state: 'visible', timeout: 8_000 }).then(() => true).catch(() => false),
    page.getByTestId('drop-zone').first().waitFor({ state: 'visible', timeout: 8_000 }).then(() => false).catch(() => false),
  ])
  if (!gate && !(await page.getByText('Lösenord').count())) return false
  const secret = process.env.DEMO_PASSWORD
  if (!secret) throw new Error('The page asks for "Lösenord": set DEMO_PASSWORD')
  await pw.first().fill(secret)
  await Promise.all([page.waitForLoadState('load'), page.getByRole('button', { name: /Logga in/i }).first().click()])
  await expect(pw).toHaveCount(0, { timeout: 15_000 })
  return true
}

/** Folder drop through the drop zone's file input (webkitdirectory); falls back to the file list. */
async function dropFolder(page: Page, dir: string) {
  const input = page.getByTestId('drop-input').first()
  await expect(input).toBeAttached()
  try {
    await input.setInputFiles(dir)
  } catch {
    await input.setInputFiles(listFiles(dir))
  }
}
function listFiles(dir: string, out: string[] = []): string[] {
  for (const n of readdirSync(dir)) {
    if (n.startsWith('.')) continue
    const p = join(dir, n)
    if (statSync(p).isDirectory()) listFiles(p, out)
    else out.push(p)
  }
  return out
}

/** Let fonts, images and animations settle before a screenshot. */
async function settle(page: Page) {
  await page.evaluate(() => document.fonts?.ready).catch(() => {})
  await page.waitForLoadState('domcontentloaded')
  await page.waitForTimeout(450)
}

/** Every screen: no horizontal overflow at 1440 and no forbidden visible text. */
async function checkScreen(page: Page, name: string) {
  const sw = await page.evaluate(() => Math.max(document.documentElement.scrollWidth, document.body.scrollWidth))
  expect.soft(sw, `${name}: page is ${sw}px wide at 1440 (horizontal overflow)`).toBeLessThanOrEqual(VIEWPORT.width)
  const text = await page.locator('body').innerText()
  for (const [label, re] of FORBIDDEN) {
    const m = re.exec(text)
    expect.soft(m ? `${label}: …${text.slice(Math.max(0, m.index - 30), m.index + 40).replace(/\s+/g, ' ')}…` : null, `${name}: forbidden text on screen`).toBeNull()
  }
}

/** Export via export-<kind> (opening export-btn first if the option sits in a menu); handles a preview with "Ladda ner". */
async function exportFile(page: Page, kind: string, ext: RegExp, shot: (n: string) => Promise<void>) {
  const option = page.getByTestId(`export-${kind}`)
  const dl = page.waitForEvent('download', { timeout: 45_000 })
  dl.catch(() => {})
  if (!(await option.filter({ visible: true }).count())) await visible(page.getByTestId('export-btn')).click()
  await visible(option).click()
  const ladda = page.locator('button:not([data-testid^="export-"])', { hasText: /Ladda ner/i }).filter({ visible: true }).first()
  const first = await Promise.race([
    dl.then(() => 'download' as const),
    ladda.waitFor({ state: 'visible', timeout: 45_000 }).then(() => 'preview' as const),
  ]).catch(() => 'none' as const)
  if (first === 'preview') { await shot(`export-${kind}-forhandsvisning`); await ladda.click() }
  const d: Download | null = await dl.catch(() => null)
  if (!d) {
    const t = await page.getByTestId('toast').allInnerTexts().catch(() => [])
    throw new Error(`export-${kind}: no download${t.length ? ` (toast: ${t.join(' ').replace(/\s+/g, ' ')})` : ''}`)
  }
  const name = d.suggestedFilename()
  expect.soft(name, `export-${kind}: file name`).toMatch(ext)
  const path = join(DOWNLOADS, name)
  await d.saveAs(path)
  const size = statSync(path).size
  expect(size, `export-${kind}: ${name} is empty`).toBeGreaterThan(500)
  checkDownload(path, kind)
  await shot(`export-${kind}-klar`)
}

/** Downloaded file: right format, and none of the forbidden words in its text. */
function checkDownload(path: string, kind: string) {
  const head = readFileSync(path).subarray(0, 4).toString('latin1')
  let text = ''
  if (path.endsWith('.pdf')) {
    expect.soft(head, `${kind}: not a PDF`).toBe('%PDF')
    const r = spawnSync('pdftotext', ['-q', '-enc', 'UTF-8', path, '-'], { encoding: 'utf8' })
    text = r.stdout ?? ''
  } else {
    expect.soft(head.slice(0, 2), `${kind}: not a zip (xlsx/docx)`).toBe('PK')
    const r = spawnSync('unzip', ['-p', path], { encoding: 'utf8', maxBuffer: 64 << 20 })
    text = (r.stdout ?? '').replace(/<[^>]+>/g, ' ')
  }
  for (const [label, re] of FORBIDDEN) {
    if (['null', 'undefined'].includes(label) && !path.endsWith('.pdf')) continue // xml attribute noise
    const m = re.exec(text)
    expect.soft(m ? `${label}: …${text.slice(Math.max(0, m.index - 30), m.index + 40).replace(/\s+/g, ' ')}…` : null, `${relative(OUT, path)}: forbidden text in export`).toBeNull()
  }
}

/** Type prices into editable anbud fields (the presenter's own numbers in the demo; test values here).
 * Prefers fields whose unit is kr, then other numeric fields, then any editable field. */
async function fillPrices(page: Page, max: number, section?: RegExp): Promise<number> {
  const sel = 'input[data-testid^="anbud-field-"], textarea[data-testid^="anbud-field-"]'
  const sec = section ? page.locator('[data-testid^="anbud-sec-"]').filter({ has: page.locator('h2').filter({ hasText: section }) }).first() : null
  const scope = sec && (await sec.count()) && (await sec.locator(sel).count()) ? sec : page
  const all = scope.locator(sel).filter({ visible: true })
  const count = await all.count()
  const kr: Locator[] = [], numeric: Locator[] = [], other: Locator[] = []
  for (let i = 0; i < count; i++) {
    const l = all.nth(i)
    if (!(await l.isEditable().catch(() => false))) continue
    const unit = await l.evaluate((e) => (e.parentElement?.querySelector('span[aria-hidden]')?.textContent ?? '').trim())
    const mode = (await l.getAttribute('inputmode')) ?? ''
    if (unit === 'kr') kr.push(l)
    else if (/numeric|decimal/.test(mode)) numeric.push(l)
    else other.push(l)
  }
  const pick = (kr.length ? kr : numeric.length ? numeric : other).slice(0, max)
  const values = ['412000', '268000', '1150000', '934000', '187000', '356000', '221000']
  for (const [i, l] of pick.entries()) {
    await l.scrollIntoViewIfNeeded()
    await l.click()
    await l.fill('')
    await l.pressSequentially(values[i % values.length], { delay: 25 })
    await l.press('Tab')
  }
  if (pick.length) await expect.soft(pick[0]).toHaveValue(/\d[\s\u00a0\u202f]\d{3}/) // thousands formatted while typing
  return pick.length
}

/** Ekorren: change the seriefaktor rate live (−8 % to −10 %) and see the hours move. */
async function changeSeriefaktor(page: Page): Promise<boolean> {
  const rates = page.locator('[data-testid^="rate-"]').filter({ visible: true })
  const n = await rates.count()
  if (!n) return false
  let target = rates.first()
  for (let i = 0; i < n; i++) {
    const r = rates.nth(i)
    const row = r.locator('xpath=ancestor::*[self::tr or @role="row" or contains(@data-testid,"post-")][1]')
    const txt = (await row.count()) ? await row.first().innerText() : await r.evaluate((e) => e.parentElement?.parentElement?.textContent ?? '')
    if (/seriefaktor/i.test(txt)) { target = r; break }
  }
  await target.scrollIntoViewIfNeeded()
  const before = await page.locator('main').first().innerText().catch(() => '')
  const tag = await target.evaluate((e) => e.tagName)
  let input = target
  if (tag !== 'INPUT') {
    const inner = target.locator('input').first()
    if (await inner.count()) input = inner
    else { await target.click(); input = page.locator('input:focus').first() }
  }
  const cur = (await input.inputValue().catch(() => '')) || '-8'
  const next = /\d/.test(cur) ? cur.replace(/\d+(?:[.,]\d+)?/, '10') : '-10'
  await input.click()
  await input.fill(next)
  await input.press('Enter')
  await page.waitForTimeout(600)
  const after = await page.locator('main').first().innerText().catch(() => '')
  return before !== after
}
