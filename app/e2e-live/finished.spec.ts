// A finished private reading, played over the invented tender: this server keeps no private reading, so the private
// server's answers to who is logged in, the list, the reading's status, its figures and its corrections are played,
// and the tender's bundle, manifest and pages are this server's. What the reading read shows on the first open only,
// and every later open and every return to Översikt lands on Översikt. Leveranskrav asks for no sign-off. A post row
// opens the post in the Källpanel, whose Mängd saves; a viewer sees the figure only. A quantity the person changed
// shows "Ändrad av dig" and Återställ, which sends the reading's figure back when the server takes it; a change another
// person made shows neither. The summary offers no download, as the export dialog belongs to the calculation (D50 b),
// and "Ladda ner" waits for a quantity being saved and downloads the version that save made (D55 a).
import { test, expect, type Page } from '@playwright/test'
import { EMAIL } from './env'

const P = 'brf-lonnen'
test.afterEach(({ page }) => page.unrouteAll({ behavior: 'ignoreErrors' }))

interface Post { nr: string; q: number | null; t: number; unit: string; lvl: string; outside?: boolean }
interface Correction { nr: string; quantity: number; who: string }

/** Plays the private server for a finished reading of the invented tender, to a person with `role`, with the
 * corrections `saved` already made and the reading's figures `read` in place of the tender's. A correction the page
 * sends is kept once `held` settles and answered as api/review.py does: a quantity back to the reading's is no
 * correction, and an assumed one confirmed as it stands is. A post the reading gave no quantity blocks the download until one is saved, and the download approves
 * only the current revision. Returns the corrections and the download and purchase list revisions the page sent. */
async function playFinished(page: Page, role: 'owner' | 'viewer', saved: Correction[] = [], read: Record<string, number> = {},
  held: Promise<void> = Promise.resolve()) {
  const res = await page.request.get(`/api/projects/${P}`)
  const run = res.headers()['x-run-id']
  const b = await res.json()
  for (const p of b.posts as Post[]) if (p.nr in read) p.q = read[p.nr]
  const files = await (await page.request.get(`/b/${P}/files.json`)).json()
  const history = saved.map((c, i) => ({ seq: i + 1, at: '2026-12-21T12:00:00Z', revision: `r${i}`, before: null, ...c }))
  const sent: { nr: string; quantity: number }[] = []
  const exported: string[] = []
  const listed: string[] = []
  let approved = ''
  const review = () => {
    const last = new Map(history.map((e) => [e.nr, e]))
    const posts = b.posts.map((p: Post) => {
      const e = last.get(p.nr)
      const corrected = !!e && (e.quantity !== p.q || e.before === e.quantity)
      const q = e && corrected ? e.quantity : p.q
      const included = !p.outside && p.lvl !== 'EXT'
      const h = included && q != null && (corrected || !['SP', 'SM'].includes(p.lvl)) ? q * p.t : 0
      return { ...p, q, h, included, corrected, whole: p.unit === 'st', original: p.q, missing: p.q == null }
    })
    const revision = `r${history.length}`
    return { role, revision, approved: approved === revision, attempt: '1',
      blocked: posts.filter((p: Post & { missing: boolean }) => p.missing && p.q == null).map((p: Post) => p.nr), hours: posts.reduce((n: number, p: { h: number }) => n + p.h, 0), posts, products: b.products, sources: [], history,
      name: P, krav: b.krav, flags: b.flags, checklist: b.checklist }
  }
  const path = (p: string) => (u: URL) => u.pathname === `/api/projects/${P}/runs/${run}${p}`
  await page.route('**/api/me', (r) => r.fulfill({ json: { email: EMAIL, id: 'person', session: 'tab', firms: [] } }))
  await page.route('**/api/projects', async (r) => r.fulfill({ json: (await (await r.fetch()).json()).map((p: { id: string }) =>
    p.id === P ? { ...p, role, removable: false, run_id: run, managed: true, client: '', place: '', deadline: '' } : { ...p, role: 'owner' }) }))
  await page.route(path(''), (r) => r.fulfill({ json: { state: 'completed', running: false, run_id: run, tender: P, own: true,
    reason: null, steps: 0, step: null, refusal: null, failure: null, total_bytes: 1, verified_bytes: 1, total_files: files.length,
    processed: files.length, total: files.length, read: {}, files } }))
  await page.route(path('/review'), (r) => r.fulfill({ json: review() }))
  await page.route(path('/review/correct'), async (r) => {
    const { nr, quantity } = r.request().postDataJSON()
    await held
    sent.push({ nr, quantity })
    const before = review().posts.find((p: Post) => p.nr === nr)?.q ?? null
    history.push({ seq: history.length + 1, at: '2026-12-21T12:00:00Z', revision: `r${history.length}`, before, nr, quantity, who: EMAIL })
    return r.fulfill({ json: review() })
  })
  await page.route(path('/review/export'), (r) => {
    const { revision } = r.request().postDataJSON()
    exported.push(revision)
    const now = review()
    if (revision !== now.revision || now.blocked.length || !now.posts.some((p) => p.included) || role !== 'owner') return r.fulfill({ status: 409, json: { error: 'stale revision' } })
    approved = revision
    return r.fulfill({ body: 'xlsx', contentType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' })
  })
  await page.route(path('/review/purchases'), (r) => {
    const { revision } = r.request().postDataJSON()
    listed.push(revision)
    const now = review()
    if (revision !== now.revision || now.blocked.length || !now.posts.some((p) => p.included) || (role !== 'owner' && !now.approved)) return r.fulfill({ status: 409, json: { error: 'stale revision' } })
    return r.fulfill({ body: '\ufeffArtikel;Mängd;Enhet;E-nummer\r\n', contentType: 'text/csv; charset=utf-8' })
  })
  return { sent, exported, listed, history }
}

/** The first open shows what the reading read; "Öppna kalkylen" opens Översikt. */
async function open(page: Page) {
  await page.goto(`/p/${P}/oversikt`)
  await expect(page.getByTestId('reading-summary')).toBeVisible()
  await page.getByRole('link', { name: 'Öppna kalkylen' }).click()
  await expect(page.getByTestId('ov-total')).toBeVisible()
}

test('a finished private reading shows what it read on the first open only, and every return to Översikt lands there', async ({ page }) => {
  await playFinished(page, 'owner')
  await page.goto(`/p/${P}/oversikt`)
  await expect(page.getByTestId('reading-summary')).toBeVisible()
  await page.getByTestId('ptab-moment').click()
  await expect(page.getByTestId('post-1.1')).toBeVisible()
  await page.getByTestId('ptab-oversikt').click()
  await expect(page.getByTestId('ov-total')).toBeVisible()
  await expect(page.getByTestId('reading-summary')).toHaveCount(0)
  await page.reload()
  await expect(page.getByTestId('ov-total')).toBeVisible()
  await expect(page.getByTestId('reading-summary')).toHaveCount(0)
})

test('Leveranskrav on a finished private reading counts no sign-offs and offers no filter by them', async ({ page }) => {
  await playFinished(page, 'owner')
  await open(page)
  await page.getByTestId('ptab-krav').click()
  await expect(page.getByTestId('krav-head')).toBeVisible()
  await expect(page.getByTestId('krav-signed')).toHaveCount(0)
  await expect(page.getByTestId('krav-flt-osign')).toHaveCount(0)
})

test('a quantity the person changed on a finished private reading goes back to the reading\'s with Återställ', async ({ page }) => {
  const { sent } = await playFinished(page, 'owner', [{ nr: '1.1', quantity: 8, who: EMAIL }])
  await open(page)
  await page.goto(`/p/${P}/moment?sel=p:1.1`)
  await expect(page.getByTestId('qty-1.1')).toHaveValue('8')
  await page.getByRole('button', { name: 'Återställ' }).click()
  await expect(page.getByTestId('qty-1.1')).toHaveValue('6')
  await expect(page.getByTestId('changed-1.1')).toHaveCount(0)
  expect(sent).toEqual([{ nr: '1.1', quantity: 6 }])
})

test('a reading\'s figure that cannot be sent back, a decimal on a whole unit, offers no Återställ', async ({ page }) => {
  await playFinished(page, 'owner', [{ nr: '1.1', quantity: 3, who: EMAIL }], { '1.1': 2.5 })
  await open(page)
  await page.goto(`/p/${P}/moment?sel=p:1.1`)
  await expect(page.getByTestId('changed-1.1')).toHaveText('Ändrad av dig')
  await expect(page.getByRole('button', { name: /Återställ/ })).toHaveCount(0)
})

test('a quantity another person changed on a finished private reading shows no "Ändrad av dig" and no Återställ', async ({ page }) => {
  for (const role of ['owner', 'viewer'] as const) {
    await page.unrouteAll({ behavior: 'ignoreErrors' })
    await page.evaluate(() => localStorage.clear()).catch(() => {})
    await playFinished(page, role, [{ nr: '1.1', quantity: 8, who: 'kollega@example.com' }])
    await open(page)
    await page.goto(`/p/${P}/moment?sel=p:1.1`)
    await expect(page.getByTestId('post-1.1')).toContainText('8')
    await expect(page.getByTestId('changed-1.1')).toHaveCount(0)
    await expect(page.getByRole('button', { name: /Återställ/ })).toHaveCount(0)
  }
})

test('the summary of a finished private reading offers no download, and "Öppna kalkylen" opens the calculation with no dialog', async ({ page }) => {
  await playFinished(page, 'owner')
  await page.goto(`/p/${P}/oversikt`)
  await expect(page.getByTestId('reading-summary')).toBeVisible()
  await expect(page.getByTestId('export-btn')).toHaveCount(0)
  await page.getByRole('link', { name: 'Öppna kalkylen' }).click()
  await expect(page.getByTestId('export-btn')).toBeVisible()
  await expect(page.getByTestId('export-dialog')).toHaveCount(0)
})

test('"Ladda ner" waits for a quantity being saved and downloads the version that save made', async ({ page }) => {
  let release!: () => void
  // Post 1.4, which the reading gave no quantity, has one saved, so nothing blocks the download
  const { exported } = await playFinished(page, 'owner', [{ nr: '1.4', quantity: 2, who: EMAIL }], {}, new Promise((ok) => (release = ok)))
  await open(page)
  await page.goto(`/p/${P}/moment?sel=p:1.1`)
  await page.getByTestId('qty-1.1').fill('8')
  await page.getByTestId('qty-1.1').press('Enter')
  await page.getByTestId('export-btn').click()
  const download = page.waitForEvent('download', { timeout: 10_000 })
  await page.getByTestId('export-xlsx').click()
  release()
  expect((await download).suggestedFilename()).toBe(`${P}.xlsx`)
  expect(exported).toEqual(['r2'])
  await expect(page.getByTestId('export-xlsx')).toHaveText('Nedladdad')
})

test('the purchase list of a finished private reading comes from the server, and says where to read it in', async ({ page }) => {
  const { listed } = await playFinished(page, 'owner', [{ nr: '1.4', quantity: 2, who: EMAIL }])
  await open(page)
  await page.getByRole('button', { name: 'Integration' }).click()
  const dialog = page.getByRole('dialog', { name: 'Integration' })
  await expect(dialog.getByText(`${(await (await page.request.get(`/api/projects/${P}`)).json()).products.length} artiklar med E-nummer och mängd.`, { exact: false })).toBeVisible()
  const file = page.waitForEvent('download')
  await dialog.getByTestId('export-csv').click()
  expect((await file).suggestedFilename()).toBe(`${P}.csv`)
  await expect(page.getByTestId('toast')).toHaveText('Mängdlistan är nedladdad. Läs in den i Symbrio för att be grossisterna om pris.')
  await expect(dialog.getByTestId('export-csv')).toHaveText('Nedladdad')
  expect(listed).toEqual(['r1'])
})

test('a post row opens the post in the Källpanel, whose Mängd saves on Enter, reverts on Escape and says when a save did not stand', async ({ page }) => {
  const { sent } = await playFinished(page, 'owner')
  await open(page)
  await page.getByTestId('ptab-moment').click()
  const row = page.getByTestId('post-1.1'), panel = page.getByTestId('kallpanel')
  await row.click()
  await expect(row).toHaveAttribute('aria-current', 'true')
  await expect(row.locator('xpath=..').locator('input')).toHaveCount(0)
  const qty = panel.getByTestId('qty-1.1')
  await expect(qty).toHaveValue('6')
  await qty.fill('9')
  await qty.press('Enter')
  await expect(panel.getByTestId('changed-1.1')).toHaveText('Ändrad av dig')
  await expect(row).toContainText('9 st × 1,5 h = 13,5 h')
  await qty.fill('4')
  await qty.press('Escape')
  await expect(qty).toHaveValue('9')
  // a save the server refuses: the figures reload, the field shows what stands, and the toast says so (D54)
  await page.route(`**/api/projects/${P}/runs/*/review/correct`, (r) => r.fulfill({ status: 500 }))
  await qty.fill('7')
  await qty.press('Enter')
  await expect(page.getByText('Post 1.1 är inte sparad.')).toBeVisible()
  await expect(qty).toHaveValue('9')
  expect(sent).toEqual([{ nr: '1.1', quantity: 9 }])
})

test('an assumed quantity becomes the person\'s when they confirm it as it stands with Bekräfta', async ({ page }) => {
  const { sent } = await playFinished(page, 'owner')
  await open(page)
  await page.goto(`/p/${P}/moment?sel=p:1.2`)
  const panel = page.getByTestId('kallpanel')
  await expect(panel.getByText('eller ändra mängden nedan')).toBeVisible()
  await panel.getByRole('button', { name: 'Bekräfta 120 m' }).click()
  await expect(page.getByTestId('toast')).toHaveText('Post 1.2 är bekräftad av dig.')
  expect(sent).toEqual([{ nr: '1.2', quantity: 120 }])
  await expect(panel.getByText('Satt av dig').first()).toBeVisible()
  await expect(panel.getByRole('button', { name: /^Bekräfta/ })).toHaveCount(0)
})

test('a confirmation that does not stand says so, and a colleague\'s that came first is not told as the person\'s', async ({ page }) => {
  const { history } = await playFinished(page, 'owner')
  await open(page)
  await page.goto(`/p/${P}/moment?sel=p:1.2`)
  const panel = page.getByTestId('kallpanel'), toast = page.getByTestId('toast')
  const correct = `**/api/projects/${P}/runs/*/review/correct`
  await page.route(correct, (r) => r.fulfill({ status: 500 }))
  await panel.getByRole('button', { name: 'Bekräfta 120 m' }).click()
  await expect(toast).toHaveText('Post 1.2 är inte sparad.')
  await expect(panel.getByRole('button', { name: 'Bekräfta 120 m' })).toBeVisible()
  await toast.getByRole('button', { name: 'Stäng' }).click()
  // a colleague confirms the same figure first, so the person's save comes on a stale revision
  await page.route(correct, (r) => {
    history.push({ seq: history.length + 1, at: '2026-12-21T12:00:00Z', revision: `r${history.length}`, before: 120, nr: '1.2', quantity: 120, who: 'kollega@example.com' })
    return r.fulfill({ status: 409, json: { error: 'stale revision' } })
  })
  await panel.getByRole('button', { name: 'Bekräfta 120 m' }).click()
  await expect(panel.getByText('Satt av en kollega').first()).toBeVisible()
  await expect(toast).toHaveCount(0)
})

test('a viewer of a finished private reading sees a post\'s quantity in the Källpanel without a field', async ({ page }) => {
  await playFinished(page, 'viewer')
  await open(page)
  await page.goto(`/p/${P}/moment?sel=p:1.1`)
  const panel = page.getByTestId('kallpanel')
  await expect(panel.getByText('Mängd', { exact: true })).toBeVisible()
  await expect(panel.getByTestId('qty-1.1')).toHaveText('6')
  await expect(panel.locator('input')).toHaveCount(0)
})

test('a question or risk found by Sök opens in Frågor och risker with the Källpanel on it', async ({ page }) => {
  await playFinished(page, 'owner')
  await open(page)
  for (const [word, tag, sel] of [['E-01', 'Fråga 1', 'f%3AF1'], ['garage i drift', 'Risk', 'f%3AF3']]) {
    await page.getByTestId('search-btn').click()
    await page.getByTestId('search-input').fill(word)
    await page.getByTestId('search-results').getByText(tag, { exact: true }).click()
    await expect(page).toHaveURL(new RegExp(`/p/${P}/fragor\\?sel=${sel}$`))
    await expect(page.getByTestId('kallpanel')).toBeVisible()
    // the second hit lands in the other list while the tab stays open: its row is shown and chosen
    const row = page.getByTestId(`fr-${decodeURIComponent(sel)}`)
    await expect(row).toBeVisible()
    await expect(row).toHaveAttribute('aria-current', 'true')
  }
})
