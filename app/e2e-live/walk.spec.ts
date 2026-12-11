// The rules that hold for any pipeline result. It walks every project the backend lists: the project list, every
// tab, every requirement and every post in the Källpanel. It saves a screenshot and the text of the list and of each
// tab, prints one line per project and fails with every finding. `./walk` runs it on real results.
import { test, expect, type Page } from '@playwright/test'
import { mkdirSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import type { ProjectBundle } from '../src/types/bundle'
import { API } from './env'

const OUT = process.env.WALK_OUT || fileURLToPath(new URL('out/walk', import.meta.url))
const ONLY = process.env.WALK_ONLY || null

const FALSE = ['Inte i underlaget', 'alla sidor är inlästa', 'Klart att skicka', 'Klar att skicka', 'Stadium EL']
const TABS = ['oversikt', 'underlag', 'krav', 'moment', 'mangder']
const NO_TABS = ['inkop', 'anbud', 'installningar']
const NO_ROUTES = ['/', '/koncern', '/nytt', '/nytt/las', '/finns-inte']
const NO_MENU = ['Koncernöversikt', 'Nytt projekt', 'Inköpslista', 'Anbud', 'Inställningar']

const ok = (p: Promise<unknown>) => p.then(() => true, () => false)

class Walk {
  /** Findings per scope (the project list, or a project's slug), each "rule at place". */
  found = new Map<string, Set<string>>()
  scope = 'projekt'
  at = 'projekt'
  opened = { requirements: 0, posts: 0 }
  private inflight = 0

  constructor(readonly page: Page) {
    page.on('request', () => this.inflight++)
    page.on('requestfinished', () => this.inflight--)
    page.on('requestfailed', (r) => {
      this.inflight--
      if (r.failure()?.errorText !== 'net::ERR_ABORTED') this.note(`request failed (${r.failure()?.errorText}) ${new URL(r.url()).pathname}`)
    })
    page.on('response', (r) => { if (r.status() >= 400) this.note(`${r.status()} on ${new URL(r.url()).pathname}`) })
    page.on('pageerror', (e) => this.note(`page error: ${e.message.split('\n')[0]}`))
  }

  note(rule: string) {
    if (!this.found.has(this.scope)) this.found.set(this.scope, new Set())
    this.found.get(this.scope)!.add(`${rule} at ${this.at}`)
  }

  /** No busy marker and no request in flight for 300 ms, or 10 s at most. */
  async settle() {
    await expect(this.page.locator('[aria-busy="true"]')).toHaveCount(0)
    for (let quiet = 0, t = 0; quiet < 3 && t < 100; t++) {
      await this.page.waitForTimeout(100)
      quiet = this.inflight > 0 ? 0 : quiet + 1
    }
  }

  /** The rules for whatever is on screen; with a name, also saves its screenshot and text. */
  async look(name?: string) {
    const { page } = this
    await this.settle()
    const text = await page.locator('body').innerText()
    for (const s of FALSE) if (text.includes(s)) this.note(`false claim "${s}"`)
    if (await page.locator('img[alt="Stadium EL"]').count()) this.note('demo firm image')
    const menu = page.getByRole('navigation', { name: 'Huvudmeny' })
    for (const t of NO_MENU) if (await menu.getByText(t, { exact: true }).count()) this.note(`hidden menu entry "${t}"`)
    for (const t of NO_TABS) if (await page.getByTestId(`ptab-${t}`).count()) this.note(`hidden tab ${t} in the menu`)
    if (await page.getByRole('button', { name: 'Sök', exact: true }).count()) this.note('hidden button "Sök"')
    if (await page.getByRole('button', { name: 'Integration', exact: true }).count()) this.note('hidden button "Integration"')
    if (await page.getByText(/^Justera\W*$/).count()) this.note('hidden action "Justera"')
    if (name) {
      mkdirSync(join(OUT, name, '..'), { recursive: true })
      writeFileSync(join(OUT, `${name}.txt`), text)
      await page.screenshot({ path: join(OUT, `${name}.png`), fullPage: true })
    }
  }

  async goto(path: string, at = path) {
    this.at = at
    await this.page.goto(path)
  }

  async redirects(path: string, to: RegExp, shows: () => Promise<unknown>) {
    await this.goto(path)
    if (!(await ok(expect(this.page).toHaveURL(to)))) return this.note(`hidden route led to ${new URL(this.page.url()).pathname}`)
    if (!(await ok(shows()))) this.note('hidden route led to a page that shows nothing')
  }

  async list(ids: string[]) {
    const { page } = this
    await this.goto('/projekt')
    for (const id of ids) await expect(page.getByTestId(`list-row-${id}`)).toContainText('Under kalkyl')
    await this.look('projekt')
    for (const path of NO_ROUTES) await this.redirects(path, /\/projekt$/, () => expect(page.getByTestId(`list-row-${ids[0]}`)).toBeVisible())
  }

  async project(slug: string) {
    const { page } = this
    const P = `/p/${slug}`
    const b: Pick<ProjectBundle, 'krav' | 'posts'> = await (await fetch(`${API}/api/projects/${encodeURIComponent(slug)}`)).json()
    for (const [i, tab] of TABS.entries()) {
      await this.goto(`${P}/${tab}`, tab)
      await expect(page.getByText('Under kalkyl').first()).toBeVisible()
      if (tab === 'krav') await page.getByTestId('krav-flt-all').click()
      if (tab === 'moment') {
        const fold = page.getByRole('button', { name: /^Fäll (ut|ihop) alla$/ })
        if ((await fold.innerText()) === 'Fäll ut alla') await fold.click()
      }
      await this.look(`${slug}/${i + 1}-${tab}`)
      const [n, of, what] = tab === 'krav' ? [await this.requirements(), b.krav.length, 'requirements']
        : tab === 'moment' ? [await this.posts(), b.posts.length, 'posts'] : [0, 0, '']
      this.at = tab
      if (n !== of) this.note(`opened ${n} of ${of} ${what} in the Källpanel`)
    }
    for (const tab of NO_TABS) await this.redirects(`${P}/${tab}`, new RegExp(`${P}/oversikt$`), () => expect(page.getByTestId('ov-total')).toBeVisible())

    this.at = 'oversikt'
    await page.keyboard.press('Control+k')
    if (await page.getByRole('dialog').count()) this.note('Ctrl+K opens a dialog')
    await page.getByTestId('export-btn').click()
    this.at = 'Ladda ner'
    const dialog = page.getByRole('dialog', { name: 'Ladda ner' })
    await expect(dialog).toBeVisible()
    if (await dialog.getByText('Integrationer').count()) this.note('hidden "Integrationer"')
    if (await dialog.getByRole('img', { name: 'Symbrio' }).count()) this.note('hidden Symbrio')
  }

  async requirements() {
    const { page } = this
    const rows = page.locator('[data-testid^="krav-"]:not([data-testid^="krav-flt-"]):not([data-testid="krav-mot"])')
    for (const id of await rows.evaluateAll((els) => els.map((e) => e.getAttribute('data-testid')!))) {
      this.at = `krav ${id.slice(5)}`
      const row = page.getByTestId(id)
      const t = await row.innerText()
      if (t.includes('Utan post') && t.includes('Finns i')) this.note('"Utan post" with posts')
      await row.click()
      await expect(page.getByTestId('kallpanel')).toBeVisible()
      await this.look()
      this.opened.requirements++
    }
    return this.opened.requirements
  }

  async posts() {
    const { page } = this
    const rows = page.locator('[data-testid^="post-"]:not([data-testid="post-tiden"])')
    for (const id of await rows.evaluateAll((els) => els.map((e) => e.getAttribute('data-testid')!))) {
      const nr = id.slice(5)
      this.at = `post ${nr}`
      await page.getByTestId(id).click()
      const panel = page.getByTestId('kallpanel')
      await expect(panel).toContainText(`Post ${nr}`)
      if (await panel.getByRole('button', { name: 'Inställningar' }).count()) this.note('a way into Inställningar from the Källpanel')
      await this.look()
      this.opened.posts++
    }
    return this.opened.posts
  }

  /** Runs one part of the walk; an error ends that part and is a finding. */
  async part(scope: string, run: () => Promise<void>) {
    this.scope = scope
    this.opened = { requirements: 0, posts: 0 }
    try {
      await run()
    } catch (e) {
      this.note(`could not walk: ${String((e as Error).message).split('\n')[0]}`)
    }
    const f = [...(this.found.get(scope) ?? [])]
    const { requirements, posts } = this.opened
    const opened = scope === 'projekt' ? '' : ` (${requirements} requirements and ${posts} posts opened)`
    console.log(f.length ? `FAIL ${scope}: ${f[0]}${f.length > 1 ? ` (and ${f.length - 1} more)` : ''}` : `pass ${scope}${opened}`)
  }
}

test.afterEach(async ({ page }) => {
  const video = page.video()
  if (!video) return
  await page.close()
  await video.saveAs(join(OUT, 'walk.webm'))
  console.log(`video of the walk: ${join(OUT, 'walk.webm')}`)
})

test('any result: nothing false, nothing hidden shows, nothing fails to load', async ({ page }) => {
  const listed: { id: string }[] = await (await fetch(`${API}/api/projects`)).json()
  const ids = listed.map((p) => p.id).filter((id) => !ONLY || id === ONLY)
  expect(ids, ONLY ? `the backend has no project ${ONLY}` : 'the backend has no project').not.toEqual([])
  test.setTimeout(120_000 + ids.length * 600_000)
  page.setDefaultTimeout(15_000)
  mkdirSync(OUT, { recursive: true })

  const w = new Walk(page)
  await w.part('projekt', () => w.list(ids))
  for (const id of ids) await w.part(id, () => w.project(id))

  const all = [...w.found].flatMap(([scope, f]) => [...f].map((s) => `${scope}: ${s}`))
  writeFileSync(join(OUT, 'findings.txt'), all.map((s) => s + '\n').join(''))
  console.log(`screenshots and text in ${OUT}`)
  expect(all).toEqual([])
})
