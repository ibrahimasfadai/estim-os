// A private reading that is done, played over the invented tender: the private server's answers (who is logged in, the
// list, the reading's status and its figures from api/review.py) are played, and the tender's files are the local
// server's. The summary of the reading offers no download, as the export dialog belongs to the calculation (D50 b).
// "Ladda ner" waits for a quantity being saved and downloads the version that save made (D55 a).
import { test, expect, type Page } from '@playwright/test'
import { readFileSync } from 'node:fs'

const ID = 'brf-lonnen'
const RUN = '20260101-120000'
const RUNS = `**/api/projects/${ID}/runs/${RUN}`
interface Post { nr: string; q: number | null; t: number; unit: string }
const BUNDLE = JSON.parse(readFileSync(new URL(`./runs/${ID}/${RUN}/bundle.json`, import.meta.url), 'utf8'))

/** The figures as the private server answers them, with the quantities saved so far. */
function figures(revision: string, saved: Record<string, number>) {
  const posts = (BUNDLE.posts as Post[]).map((p) => {
    const q = saved[p.nr] ?? p.q
    return { ...p, q, h: (q ?? 0) * p.t, included: true, corrected: p.nr in saved, whole: p.unit === 'st', original: p.q, missing: p.q == null }
  })
  return {
    role: 'owner', revision, approved: false, attempt: 'a1', blocked: posts.filter((p) => p.q == null).map((p) => p.nr),
    hours: posts.reduce((s, p) => s + p.h, 0), posts, products: BUNDLE.products, sources: [], history: [],
    name: BUNDLE.meta.name, krav: BUNDLE.krav, flags: BUNDLE.flags, checklist: BUNDLE.checklist,
  }
}

/** Plays the private server for the person, the owner of the tender, whose reading is done. Post 1.4, which the reading
 * gave no quantity, already has one saved, so nothing blocks the download. A saved quantity waits for `release`. */
async function playFinished(page: Page) {
  const saved: Record<string, number> = { '1.4': 2 }
  let shown = figures('r1', saved)
  let release!: () => void
  const held = new Promise<void>((ok) => (release = ok))
  const exported: string[] = []
  await page.route('**/api/me', async (r) => r.fulfill({ json: { ...(await (await r.fetch()).json()), id: 'person-1', session: 'session-1', firms: [] } }))
  await page.route('**/api/projects', async (r) => r.fulfill({
    json: (await (await r.fetch()).json()).map((p: { id: string; name: string; addedAt: string }) => p.id === ID
      ? { id: ID, name: p.name, run_id: RUN, addedAt: p.addedAt, removable: false, managed: true, client: '', place: '', deadline: '', role: 'owner' }
      : { ...p, role: 'owner' }),
  }))
  await page.route(RUNS, (r) => r.fulfill({ json: {
    state: 'completed', running: false, run_id: RUN, tender: ID, own: true, reason: null, steps: 3, step: null, refusal: null,
    failure: null, total_bytes: 1000, verified_bytes: 1000, total_files: 1, processed: 1, total: 2,
    read: { 'Beskrivning.pdf': 2 }, files: [{ name: 'Beskrivning.pdf', bytes: 1000, kind: 'pdf', pages: 2 }],
  } }))
  await page.route(`${RUNS}/review`, (r) => r.fulfill({ json: shown }))
  await page.route(`${RUNS}/review/correct`, async (r) => {
    const { revision, nr, quantity } = r.request().postDataJSON()
    await held
    if (revision !== shown.revision) return r.fulfill({ status: 409, json: { error: 'stale revision' } })
    saved[nr] = quantity
    shown = figures(`r${Object.keys(saved).length}`, saved)
    return r.fulfill({ json: shown })
  })
  await page.route(`${RUNS}/review/export`, (r) => {
    const { revision } = r.request().postDataJSON()
    exported.push(revision)
    if (revision !== shown.revision || shown.blocked.length) return r.fulfill({ status: 409, json: { error: 'stale revision' } })
    shown = { ...shown, approved: true }
    return r.fulfill({ body: 'xlsx', contentType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' })
  })
  return { exported, release }
}

test.afterEach(({ page }) => page.unrouteAll({ behavior: 'ignoreErrors' }))

test('the summary of a finished private reading offers no download, and "Öppna kalkylen" opens the calculation with no dialog', async ({ page }) => {
  await playFinished(page)
  await page.goto(`/p/${ID}/oversikt`)
  const open = page.getByRole('link', { name: 'Öppna kalkylen' })
  await expect(open).toBeVisible()
  await expect(page.getByTestId('export-btn')).toHaveCount(0)
  await open.click()
  await expect(page.getByTestId('export-btn')).toBeVisible()
  await expect(page.getByTestId('export-dialog')).toHaveCount(0)
})

test('"Ladda ner" waits for a quantity being saved and downloads the version that save made', async ({ page }) => {
  const server = await playFinished(page)
  // The summary was shown in this browser before, so the reading opens on its tabs.
  await page.addInitScript((key) => localStorage.setItem(key, '1'), `estim.summary.${ID}.${RUN}`)
  await page.goto(`/p/${ID}/moment`)
  await page.getByTestId('post-1.1').click()
  await page.getByTestId('qty-1.1').fill('8')
  await page.getByTestId('qty-1.1').press('Enter')
  await page.getByTestId('export-btn').click()
  const download = page.waitForEvent('download', { timeout: 10_000 })
  await page.getByTestId('export-xlsx').click()
  server.release()
  expect((await download).suggestedFilename()).toBe(`${BUNDLE.meta.name}.xlsx`)
  expect(server.exported).toEqual(['r2'])
  await expect(page.getByTestId('export-xlsx')).toHaveText('Nedladdad')
})
