// Upload an invented tender. Hold the stand-in at the frame and publish checked groups from the test process.
import { test, expect, type Page } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { readdirSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { resolveQuote } from '../src/lib/refs'
import { API, GATEWAY } from './env'

const repo = fileURLToPath(new URL('../..', import.meta.url))
const standin = (what: object) => fetch(`${GATEWAY}/standin`, { method: 'POST', body: JSON.stringify(what) })
const quote = '6 st laddboxar monteras på vägg i garaget.'
const ref = { d: 'D1', p: 1, line: 1, endLine: 1, q: quote }
const first = { text: 'Montera sex laddboxar i garaget enligt D1', refs: [ref] }
const named = 'Montera sex laddboxar i garaget enligt Beskrivning'
const next = { text: 'Lastbalansera laddplatserna', refs: [{ ...ref, line: 2, endLine: 2, q: 'Lastbalansering ska ingå för samtliga laddplatser.' }] }

function publish(run: string, rows: object[], pages: number, tallies: object[] = []) {
  execFileSync(join(repo, '.venv/bin/python'), ['-I', '-c', `
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from pipeline.preview import publish
publish(Path(sys.argv[2]), json.loads(sys.argv[3]), int(sys.argv[4]), 2, json.loads(sys.argv[5]))
`, repo, run, JSON.stringify(rows), String(pages), JSON.stringify(tallies)])
}

test.afterEach(async () => { await standin({}) })

test('checked quotes during upload open only the live page, disappear on cancel and start afresh on retry', async ({ page }) => {
  const edits: string[] = []
  page.on('request', (r) => { if (r.url().includes('/changes') && r.method() !== 'GET') edits.push(r.url()) })
  await standin({ hold: ['frame'] })
  await page.goto('/nytt')
  const chooser = page.waitForEvent('filechooser')
  await page.getByRole('button', { name: 'Välj filer eller zip' }).click()
  await (await chooser).setFiles(join(repo, 'app/e2e-live/tender/Brf Lönnen/Beskrivning.pdf'))
  await expect(page.getByTestId('file-check')).toContainText('Beskrivning.pdf', { timeout: 20_000 })
  const slug = page.url().split('/p/')[1].split('/')[0]
  const project = join(process.env.ESTIM_LIVE_STATE!, 'runs', slug)
  const id = readdirSync(project)[0]
  const run = join(project, id)
  const snapshot = join(run, 'preview.json')
  const list = page.getByTestId('requirements-preview')
  await expect(list).toHaveCount(0)
  publish(run, [first, { text: 'Utan källa', refs: [] }], 1)
  await expect(list).toContainText('Preliminär kravlista')
  await expect(list).toContainText('Läst 1 av 2 sidor')
  await expect(list).toContainText(named)
  await expect(list).toContainText(quote)
  await expect(list).not.toContainText('Utan källa')
  await expect(list.locator('input, textarea, [contenteditable]')).toHaveCount(0)
  const link = list.getByRole('button', { name: 'Beskrivning.pdf · sida 1' }).first()
  // The text can be checked before the worker has drawn this page.
  await page.route('**/preview/page?*', (route) => route.fulfill({ status: 404 }), { times: 1 })
  await link.click()
  await expect(list).toContainText('Väntar på sidan')
  const source = list.getByTestId('source-page')
  const image = source.locator('img')
  await expect(image).toHaveJSProperty('complete', true, { timeout: 15_000 })
  expect(await image.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBeGreaterThan(0)
  const url = (await image.getAttribute('src'))!
  expect(url).toContain(`/api/projects/${slug}/runs/${id}/preview/page?`)
  const lines = JSON.parse(readFileSync(join(run, 'b/lines/D1.json'), 'utf8'))
  const finalBoxes = resolveQuote(lines, ref.p, ref.q, ref.line, ref.endLine)!
  const highlights = source.locator('[data-focus=true]')
  await expect(highlights).toHaveCount(finalBoxes.length)
  const painted = await highlights.evaluateAll((elements) => elements.map((el) => {
    const { left, top, width, height } = (el as HTMLElement).style
    return [left, top, width, height].map(parseFloat)
  }))
  expect(painted.length).toBeGreaterThan(0)
  painted.forEach((rect, i) => rect.forEach((n, k) => expect(n).toBeCloseTo(finalBoxes[i][k], 3)))
  publish(run, [first, next], 2)
  await expect(list).toContainText('Läst 2 av 2 sidor')
  await expect(list).toContainText(next.text)
  await expect(image).toHaveAttribute('src', url)
  await page.screenshot({ path: test.info().outputPath('preview-1440.png'), fullPage: true, animations: 'disabled' })
  await page.setViewportSize({ width: 390, height: 844 })
  await page.reload()
  await expect(list).toContainText(named)
  await expect(list.getByTestId('source-page')).toHaveCount(0)
  await link.click()
  await expect(image).toHaveJSProperty('complete', true)
  await expect(list.getByTestId('source-viewer')).not.toContainText('100 %')
  await expect(source.locator('[data-focus=true]')).toBeInViewport({ ratio: 0.9 })
  expect(await list.evaluate((el) => el.scrollWidth <= el.clientWidth && el.getBoundingClientRect().right <= window.innerWidth)).toBe(true)
  await page.screenshot({ path: test.info().outputPath('preview-390.png'), fullPage: true, animations: 'disabled' })

  // An earlier group finishes last. Keep the actual viewer mounted, even below the five-row cutoff.
  await image.evaluate((img) => img.setAttribute('data-opened', 'before'))
  const earlier = Array.from({ length: 5 }, (_, i) => ({ ...first, text: `Tidigare krav ${i + 1}` }))
  publish(run, [...earlier, first, next], 2)
  await expect(list).toContainText('7 krav hittills')
  await expect(image).toHaveAttribute('data-opened', 'before')
  await expect(image).toHaveAttribute('src', url)
  await expect(highlights).toBeInViewport({ ratio: 0.9 })
  await expect(list).not.toContainText(next.text)
  await list.getByRole('button', { name: 'Visa 1 krav till' }).click()
  await expect(list).toContainText(next.text)
  await expect(image).toHaveAttribute('data-opened', 'before')

  await page.getByTestId('reading-now').scrollIntoViewIfNeeded()
  await expect(source).not.toBeInViewport()
  publish(run, [{ ...first, text: 'Allra första kravet' }, ...earlier, first, next], 2)
  await expect(list).toContainText('8 krav hittills')
  await expect(page.getByTestId('reading-now')).toBeInViewport()
  await expect(image).toHaveAttribute('data-opened', 'before')

  writeFileSync(snapshot, JSON.stringify({ ...JSON.parse(readFileSync(snapshot, 'utf8')), rows: null }))
  await expect(list).toHaveCount(0)
  const counts = page.getByTestId('tallies-preview')
  const tally = { what: 'Laddboxar i garaget', n: 6, how: 'Enligt D1', src: ref, refs: [ref] }
  publish(run, [], 2, [tally])
  await expect(counts).toContainText('Enligt Beskrivning')
  await expect(counts).toContainText('Angiven antalskälla')
  await expect(list).toHaveCount(0)
  await counts.getByRole('button', { name: 'Beskrivning.pdf · sida 1' }).click()
  const opened = counts.getByTestId('source-page').locator('img')
  await expect(opened).toHaveAttribute('src', url)
  await opened.evaluate((img) => img.setAttribute('data-opened', 'before'))
  publish(run, [first], 2, [{ ...tally, src: null }, ...earlier.map((r) => ({ ...tally, what: r.text, n: null })), tally])
  await expect(list).toContainText(named)
  await expect(counts).toContainText('Okänt antal')
  await expect(counts).toContainText('Ingen särskild antalskälla')
  await expect(opened).toHaveAttribute('data-opened', 'before')
  await expect(counts.locator('input, textarea, [contenteditable]')).toHaveCount(0)

  const stale = readFileSync(snapshot)
  await page.getByTestId('reading-cancel').click()
  await expect(list).toHaveCount(0)
  await expect(counts).toHaveCount(0)
  await expect(page.getByTestId('reading-now')).toHaveText('Läsningen är avbruten')
  expect((await page.request.get(url)).status()).toBe(404)
  await page.getByTestId('reading-retry').click()
  await expect(page.getByTestId('reading-cancel')).toBeVisible()
  writeFileSync(snapshot, stale)
  await page.reload()
  await expect(page.getByTestId('file-check')).toBeVisible()
  await expect(list).toHaveCount(0)
  publish(run, [next], 1)
  await expect(list).toContainText(next.text)
  await expect(list).not.toContainText(named)
  expect((await page.request.get(url)).status()).toBe(404)
  await standin({ go: true })
  await expect(page.getByTestId('ov-total')).toBeVisible({ timeout: 30_000 })
  await expect(list).toHaveCount(0)
  expect(edits).toEqual([])
})

const project = { id: 'prov', name: 'Prov', run_id: 'r1', addedAt: '2026-01-01T10:00:00Z', removable: true }
const start = { at: project.addedAt, step: 'run', event: 'start' }
const end = { ...start, event: 'end', outcome: 'cancelled' }
const active = [start, { ...start, step: 'frame' }]
const routeRun = '**/api/projects/prov/runs/r1**'
const cancelled = 'Läsningen är avbruten'
const gate = () => {
  let release!: () => void
  const wait = new Promise<void>((done) => { release = done })
  return { wait, release }
}

async function openReading(page: Page) {
  await page.route('**/api/projects', (r) => r.fulfill({ json: [{ ...project, reading: { running: true, end: null } }] }))
  await page.goto('/p/prov/oversikt')
  await expect(page.getByTestId('reading-now')).toHaveText('Lägger upp kalkylens poster')
}

test('the first poll must identify the attempt before cancel can signal a reader', async ({ page }) => {
  await standin({ hold: ['frame'] })
  const headers = { Origin: API }
  const base = '/api/projects/hallen'
  const file = readFileSync(join(repo, 'app/e2e-live/tender/Brf Lönnen/Beskrivning.pdf'))
  const upload = await page.request.post(base, { headers, multipart: { file: { name: 'El.pdf', mimeType: 'application/pdf', buffer: file } } })
  expect(upload.status()).toBe(202)
  const path = base + '/runs/' + (await upload.json()).run_id
  const status = async () => {
    const r = await page.request.get(path)
    return { ...await r.json(), attempt: r.headers()['x-reading-attempt'] }
  }
  const act = (action: string, attempt: string) => page.request.post(path + '/' + action, { headers: { ...headers, 'X-Reading-Attempt': attempt } })
  const release = gate()
  let observed = ''
  try {
    await expect.poll(async () => !!(await status()).files, { timeout: 15_000 }).toBe(true)
    await page.route('**' + path + '?preview=latest', async (route) => {
      const response = await route.fetch()
      observed = response.headers()['x-reading-attempt']
      await release.wait
      await route.fulfill({ response })
    }, { times: 1 })
    await page.goto('/p/hallen/oversikt')
    await expect.poll(() => observed).toBeTruthy()
    const cancel = page.getByTestId('reading-cancel')
    await expect(cancel).toBeDisabled({ timeout: 1500 })
    expect((await act('cancel', observed)).status()).toBe(202)
    await expect.poll(async () => (await status()).running).toBe(false)
    expect((await act('retry', (await status()).attempt)).status()).toBe(202)
    const retry = await status()
    expect(retry.attempt).not.toBe(observed)
    expect(await cancel.isDisabled()).toBe(true)
    release.release()
    const response = page.waitForResponse('**' + path + '/cancel')
    await cancel.click()
    const stale = await response
    expect(stale.request().headers()['x-reading-attempt']).toBe(observed)
    expect(stale.status()).toBe(409)
    expect(await status()).toMatchObject({ running: true, attempt: retry.attempt })
  } finally {
    release.release()
    await standin({ go: true })
  }
})

test('an open stopped reading resumes preview polls when the shell sees a retry elsewhere', async ({ page }) => {
  await externalRetry(page, 'shell')
})

test('returning to a stopped reading discovers a retry when no other project is active', async ({ page }) => {
  await externalRetry(page, 'focus')
})

test('a stopped tab that returns during startup learns when the other tab finishes retrying', async ({ page }) => {
  await externalRetry(page, 'tab')
})

async function externalRetry(page: Page, trigger: 'focus' | 'shell' | 'tab') {
  const running = { ...project, reading: { running: true, end: null } }
  const files = [{ name: 'Ritning.dwg', kind: 'unread', reason: 'dwg', bytes: 42, pages: 0 }]
  const original = gate()
  const resumed = gate()
  let retry = false
  let polls = 0
  await page.route('**/api/projects', (r) => r.fulfill({ json: retry ? [running] : [
    { ...project, reading: { running: false, end } }, ...(trigger === 'shell' ? [{ ...running, id: 'andra', name: 'Andra' }] : []),
  ] }))
  // The other project finishes, so the shell refreshes the project list on the open wait screen.
  await page.route('**/api/projects/andra/runs/r1', (r) => r.fulfill({ json: {
    run_id: 'r1', running: false, files: null, events: [start, { ...end, outcome: 'done' }], now: new Date().toISOString(),
  } }))
  await page.route(routeRun, async (route) => {
    const running = retry
    const headers = { 'X-Reading-Attempt': running ? 'b' : 'a' }
    const events = running ? [start, end, ...active] : [start, end]
    const wantsList = new URL(route.request().url()).searchParams.has('preview')
    const preview = running && wantsList ? {
      slug: 'prov', run_id: 'r1', attempt: 'b', version: 'b1', processed: 1, total: 3,
      docs: [{ id: 'D1', name: 'Beskrivning', printed: false }],
      rows: [{ ...first, refs: [{ ...ref, name: 'Beskrivning.pdf', ar: 1.5, ocr: false, boxes: [[1, 2, 3, 4]] }] }],
    } : undefined
    if (!running) await original.wait
    if (preview) { polls++; await resumed.wait }
    await route.fulfill({ headers, json: { run_id: 'r1', running, files, events, preview, now: new Date().toISOString() } })
  })
  try {
    await page.goto('/p/prov/oversikt')
    const resume = page.getByTestId('reading-retry')
    const cancel = page.getByTestId('reading-cancel')
    const check = page.getByTestId('file-check')
    await expect(resume).toBeDisabled()
    original.release()
    await expect(resume).toBeEnabled()
    await expect(check).toContainText('Ritning.dwg')
    if (trigger === 'tab') {
      const peer = await page.context().newPage()
      try {
        await peer.route('**/api/projects', (r) => r.fulfill({ json: [{ ...project, reading: { running: false, end } }] }))
        await peer.route(routeRun, async (r) => {
          if (r.request().method() === 'POST') {
            const refreshed = page.waitForResponse('**/api/projects')
            await page.evaluate(() => window.dispatchEvent(new Event('focus')))
            await refreshed
            retry = true
            return r.fulfill({ status: 202, json: { run_id: 'r1' } })
          }
          return r.fulfill({ headers: { 'X-Reading-Attempt': 'a' }, json: {
            run_id: 'r1', running: false, files, events: [start, end], now: new Date().toISOString(),
          } })
        })
        await peer.goto('/p/prov/oversikt')
        await peer.getByTestId('reading-retry').click()
        await expect(cancel).toBeVisible({ timeout: 5000 })
      } finally {
        await peer.close()
      }
    } else retry = true
    if (trigger === 'focus') await page.evaluate(() => window.dispatchEvent(new Event('focus')))
    await expect(cancel).toBeVisible({ timeout: 15_000 })
    await expect.poll(() => polls, { timeout: 3000 }).toBeGreaterThan(0)
    await expect(check).toContainText('Ritning.dwg')
    await expect(cancel).toBeDisabled()
    resumed.release()
    await expect(page.getByTestId('requirements-preview')).toContainText(named)
    await expect(cancel).toBeEnabled()
    await expect.poll(() => polls).toBeGreaterThan(1)
  } finally {
    original.release()
    resumed.release()
  }
}

test('a late foreground reply cannot revive a cancelled list and a late background reply cannot undo a same-id retry', async ({ page }) => {
  const foreground = gate()
  const background = gate()
  let attempt = 'a'
  let events = active
  let paused = ''
  let sawRetry = false
  await page.route(routeRun, async (route) => {
    const request = route.request()
    const url = new URL(request.url())
    if (request.method() === 'POST') {
      expect(request.headers()['x-reading-attempt']).toBe(attempt)
      attempt = attempt === 'a' ? 'b' : 'c'
      events = [...events, ...active]
      return route.fulfill({ status: 202, json: { run_id: 'r1' } })
    }
    const version = url.searchParams.get('preview')
    const headers = { 'X-Reading-Attempt': attempt }
    const running = events.at(-1) !== end
    const preview = running && version ? {
      slug: 'prov', run_id: 'r1', attempt, version: attempt, processed: 1, total: 3,
      docs: [{ id: 'D1', name: 'Elbeskrivning', printed: false }, { id: 'D2', name: 'Bilaga', printed: true }],
      rows: [{ text: `Krav ${attempt} för dörr D2 enligt D1`, refs: [{ ...ref, name: 'Elbeskrivning.pdf', ar: 1.5, ocr: false, boxes: [[1, 2, 3, 4]] }] }],
    } : undefined
    const json = { run_id: 'r1', running, files: null, events, now: new Date().toISOString(), preview }
    if (version === 'a' && !paused) {
      paused = 'foreground'
      events = [...events, end]
      await foreground.wait
    } else if (version && attempt === 'b') {
      sawRetry = true
    } else if (!version && attempt === 'b' && paused === 'foreground' && sawRetry) {
      paused = 'background'
      events = [...events, end]
      await background.wait
    }
    await route.fulfill({ json, headers })
  })
  await openReading(page)
  const list = page.getByTestId('requirements-preview')
  const title = page.getByTestId('reading-now')
  await expect(list).toContainText('Krav a för dörr D2 enligt D1')
  await expect(title).toHaveText(cancelled, { timeout: 15_000 })
  expect(paused).toBe('foreground')
  await expect(list).toHaveCount(0)
  const delayed = page.waitForResponse('**/runs/r1?preview=a')
  foreground.release()
  await (await delayed).finished()
  await page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))
  expect(await title.textContent()).toBe(cancelled)
  expect(await list.count()).toBe(0)
  await page.getByTestId('reading-retry').click()
  await expect(list).toContainText('Krav b')
  await expect(title).toHaveText(cancelled, { timeout: 15_000 })
  expect(paused).toBe('background')
  await page.getByTestId('reading-retry').click()
  await expect(list).toContainText('Krav c')
  const older = page.waitForResponse('**/runs/r1')
  background.release()
  await (await older).finished()
  await page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))
  expect(await list.count()).toBe(1)
  expect(await list.textContent()).toContain('Krav c')
  await expect(page).toHaveTitle('Läses · Prov')
})

test('ordinary reading still shows cancellation while the cancel response is pending', async ({ page }) => {
  const cancel = gate()
  let running = true
  await page.route(routeRun, async (route) => {
    if (route.request().method() === 'POST') {
      running = false
      await cancel.wait
      return route.fulfill({ status: 202, json: { run_id: 'r1' } })
    }
    await route.fulfill({ headers: { 'X-Reading-Attempt': 'a' }, json: {
      run_id: 'r1', running, files: null, events: running ? active : [...active, end], now: new Date().toISOString(),
    } })
  })
  await openReading(page)
  await page.getByTestId('reading-cancel').click()
  await expect(page.getByTestId('reading-now')).toHaveText(cancelled)
  await expect(page.getByTestId('reading-retry')).toBeDisabled()
  cancel.release()
  await expect(page.getByTestId('reading-retry')).toBeEnabled()
})
