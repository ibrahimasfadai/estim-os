// bun test src/project/tabs/underlag.test.tsx
// Underlag's one-file view (reference design §9 "One file"): a file opens at a page with its item's box dark, a link
// from another tab leaves a way back (§7.5), and a private reading shows only the pages it keeps (api/review.py, cited).
// The tab is drawn to HTML with an invented project.
// @ts-ignore bun:test types are not installed for the app tsconfig
import { expect, test } from 'bun:test'
import { renderToString } from 'react-dom/server'
import { MemoryRouter, type InitialEntry } from 'react-router'
import { invented, withCounts } from '../invented'
import { computeCalc } from '../../lib/calc'
import { emptyProj } from '../../state/store'
import type { ProjectBundle, Ref } from '../../types/bundle'
import type { Cited, Review } from '../../types/review'
import { ProjectContext, type ProjectCtx } from '../context'
import { SourceViewer } from '../Kallpanel/SourceViewer'
import { backLabel } from '../underlag'
import Underlag from './Underlag'


/** A private reading that cites pages 2 and 5 of El. */
const review = { role: 'editor', sources: [2, 5].map((p) => ({ d: 'el', p, q: '', line: 0, endLine: 0, name: '', boxes: [], ar: 1.414, ocr: false }) as Cited) } as unknown as Review
const doc = (id: string) => invented.docs.find((d) => d.id === id)!

function draw(node: React.ReactNode, b: ProjectBundle, at: InitialEntry, own: Partial<ProjectCtx> = {}) {
  const st = emptyProj()
  const ctx: ProjectCtx = {
    id: b.meta.id, b, m: { id: b.meta.id, docs: {} }, files: null, st, calc: computeCalc(b, st),
    doc: (d) => b.docs.find((x) => x.id === d), sel: null, select: () => {}, fold: () => {}, target: null, openRef: () => {},
    review: null, edits: 'all', correct: () => {}, reload: async () => {}, saved: async () => null, ...own,
  }
  return renderToString(<MemoryRouter initialEntries={[at]}><ProjectContext.Provider value={ctx}>{node}</ProjectContext.Provider></MemoryRouter>)
}
/** Whether the page arrows can be pressed: [Föregående sida, Nästa sida]. */
const arrows = (html: string) => ['Föregående sida', 'Nästa sida'].map((name) => !new RegExp(`<button[^>]*disabled=""[^>]*aria-label="${name}"`).test(html))
/** The tags of the dark or the light boxes on the page. */
const tags = (html: string, focus: boolean) => [...html.matchAll(new RegExp(`data-focus="${focus}"[^>]*>(?:<span[^>]*>([^<]*)</span>)?`, 'g'))].map((m) => m[1]).filter(Boolean)
const dark = (html: string) => tags(html, true)

test('on a private reading the file select offers the files with kept pages, and the arrows step through those pages', () => {
  const priv = (page: number) => draw(<Underlag />, invented, `/p/kv-tallen/underlag?doc=el&page=${page}`, { review, edits: 'quantity' })
  const at2 = priv(2)
  expect(at2).toContain('>Allt underlag · ')
  expect(at2).toContain(`>${doc('el').name} · 33 sidor</option>`)
  expect(at2).not.toContain(`>${doc('af').name} · `)
  expect(at2).toContain('Sida 2 av 33')
  expect(arrows(at2)).toEqual([false, true])
  expect(arrows(priv(5))).toEqual([true, false])

  // a run this browser keeps offers every file and steps through every page, and no page shows thumbnails
  const kept = draw(<Underlag />, invented, '/p/kv-tallen/underlag?doc=el&page=5')
  expect(kept).toContain(`>${doc('af').name} · 28 sidor</option>`)
  expect(kept).toContain(`>${doc('obj').name} · lista</option>`)
  expect(arrows(kept)).toEqual([true, true])
  expect(kept).not.toContain('aria-label="Sidor"')
  expect(draw(<SourceViewer shown={{ d: 'el', p: 5 }} refs={[]} mode="narrow" pulse={false} />, invented, '/p/kv-tallen/moment')).not.toContain('aria-label="Sidor"')
})

test('a link from another tab opens the file at its page with the item dark and a way back', () => {
  const box: Ref = { d: 'el', p: 11, r: [[20, 30, 40, 2]] }
  const b = { ...invented, posts: invented.posts.map((x) => (x.nr === '2.1' ? { ...x, refs: [box], qtyRefs: [] } : x)) }
  const name = b.posts.find((x) => x.nr === '2.1')!.name
  const back = { label: backLabel(b, 'moment', 'p:2.1'), to: '/p/kv-tallen/moment?sel=p%3A2.1', y: 0 }
  const linked = draw(<Underlag />, b, { pathname: '/p/kv-tallen/underlag', search: '?doc=el&page=11&sel=p%3A2.1', state: { back } }, { sel: 'p:2.1' })
  expect(linked).toContain(`Tillbaka till Kalkyl · 2.1 ${name}`)
  expect(linked).toContain('Sida 11 av 33')
  expect(dark(linked)).toEqual(['2.1'])
  expect(linked).toContain('Den här sidan: Gav poster')

  // the same page opened in Underlag itself has no way back, and nothing dark until a box is picked
  const own = draw(<Underlag />, b, '/p/kv-tallen/underlag?doc=el&page=11')
  expect(own).not.toContain('Tillbaka till')
  expect(dark(own)).toEqual([])
  expect(tags(own, false)).toContain('2.1')

  // two posts that quote the same words are one box, so the fills do not add up to a picked one
  const both = { ...b, posts: b.posts.map((x) => (x.nr === '2.2' ? { ...x, refs: [box], qtyRefs: [] } : x)) }
  expect(tags(draw(<Underlag />, both, '/p/kv-tallen/underlag?doc=el&page=11'), false).filter((t) => t.startsWith('2.'))).toEqual(['2.1'])
})

test('a page with only a question gave posts, in its legend and on the list of files, and a link tags the question as a flag where a pick here keeps its number', () => {
  const at: Ref = { d: 'el', p: 2, r: [[20, 40, 30, 2]] }
  const b = { ...invented, flags: invented.flags.map((f) => (f.id === 'f1' ? { ...f, refs: [at] } : f)) }
  const search = '?doc=el&page=2&sel=f%3Af1'
  const picked = draw(<Underlag />, b, `/p/kv-tallen/underlag${search}`, { sel: 'f:f1' })
  expect(picked).toContain('Den här sidan: Gav poster · 1 fråga')
  expect(picked).toContain('Gav poster · 1 sak i kalkylen')
  // the list's totals count the page with the pages that gave posts, as the legend names it
  const gave = (bb: ProjectBundle) => draw(<Underlag />, bb, '/p/kv-tallen/underlag').match(/Gav poster<\/span><span class="num">([^<]+)</)?.[1]
  const none = { ...invented, flags: invented.flags.map((f) => (f.id === 'f1' ? { ...f, refs: [] } : f)) }
  expect(Number(gave(b))).toBe(Number(gave(none)) + 1)
  expect(dark(picked)).toEqual(['F1'])
  const back = { label: 'Översikt', to: '/p/kv-tallen/oversikt', y: 0 }
  expect(dark(draw(<Underlag />, b, { pathname: '/p/kv-tallen/underlag', search, state: { back, hit: at } }, { sel: 'f:f1' }))).toEqual(['!'])
})

test('a scanned page that gave a post counts as scanned on the list of files and in its legend', () => {
  const b = { ...invented, posts: invented.posts.map((x, i) => (i ? x : { ...x, refs: [...x.refs, { d: 'el', p: 2 }] })) }
  const m = { id: 'kv-tallen', docs: { el: { pages: 33, ocr: [2] } } } as unknown as ProjectCtx['m']
  expect(draw(<Underlag />, b, '/p/kv-tallen/underlag', { m })).toContain('1 sida skannad, svårläst')
  expect(draw(<Underlag />, b, '/p/kv-tallen/underlag?doc=el&page=2', { m })).toContain('Den här sidan: Skannad, svårläst · 1 post')
})

test('the way back names the tab and what was open on it', () => {
  const k = { ...invented.krav[0], text: `${'Kabelstegar '.repeat(6)}ska monteras.` }
  const b = { ...invented, krav: [k, ...invented.krav.slice(1)] }
  expect(backLabel(b, 'moment', 'p:2.1')).toBe(`Kalkyl · 2.1 ${b.posts.find((x) => x.nr === '2.1')!.name}`)
  expect(backLabel(b, 'krav', `k:${k.id}`)).toBe(`Leveranskrav · ${k.text.slice(0, 46).trim()}…`)
  expect(backLabel(b, 'oversikt', 'p:2.1')).toBe('Översikt')
  expect(backLabel(b, 'inkop', 'prod:L1')).toBe('föregående vy')
})

/** A document's row on the list of files, from its name to the end of its notes. */
const docRow = (html: string, id: string) => { const a = html.indexOf(`data-testid="ul-doc-${id}"`); return html.slice(a, html.indexOf('</button>', a)) }

test('a drawing is typed Ritning on the list of files, as the viewer names it, by its sheet', () => {
  const html = draw(<Underlag />, invented, '/p/kv-tallen/underlag')
  expect(docRow(html, 'e301')).toContain('>Ritning</span>')
  expect(docRow(html, 'el')).toContain('>PDF</span>')
})

test('a file that gave no post reads Inget för el, even where its pages gave requirements', () => {
  const k = { id: 'kx', text: 'Flytten sköts av beställaren.', cat: 'villkor', status: 'info' as const, refs: [{ d: 'flytt', p: 1 }, { d: 'flytt', p: 2 }] }
  const html = draw(<Underlag />, { ...invented, krav: [...invented.krav, k] }, '/p/kv-tallen/underlag')
  expect(docRow(html, 'flytt')).toContain('Inget för el')
  expect(docRow(html, 'flytt')).not.toContain('Allt medräknat')
  expect(docRow(html, 'kut')).toContain('Allt medräknat')
})

test('an Excel file is a list, not pages, in its row, the file select and the totals, as a pipeline result types it', () => {
  // the pipeline gives an Excel file the page view (pipeline/check.py)
  const html = draw(<Underlag />, invented, '/p/kv-tallen/underlag').replaceAll('<!-- -->', '')
  expect(html).toContain('>7 filer · 65 sidor + 2 listor<')
  expect(docRow(html, 'obj')).not.toContain('sida')
  expect(html).toContain(`>${doc('obj').name} · lista</option>`)
})

test("a sheet that a post's things are counted on gave the post, and opened from its chip has a dark ring around each and a light one for another post's", () => {
  const b = withCounts({ 6.1: { taken: true, labels: { L2: { 'e301:1': 1 } } }, 6.3: { taken: true, labels: { L1: { 'e301:1': 2 } } } })
  const at = (sel: string | null, hit?: Ref) => draw(<Underlag />, b, { pathname: '/p/kv-tallen/underlag', search: '?doc=e301&page=1', state: { hit } }, { sel }).replaceAll('<!-- -->', '')
  const boxes = (html: string) => [...html.matchAll(/data-box="1" data-focus="(true|false)"( data-mark="true")?/g)].map((m) => (m[2] ? 'ring ' : 'box ') + (m[1] === 'true' ? 'dark' : 'light'))
  const linked = at('p:6.3', { d: 'e301', p: 1 })
  expect(boxes(linked)).toEqual(['ring light', 'ring dark', 'ring dark'])
  expect(linked).toContain('Den här sidan: Gav poster · 2 poster')
  // without a post picked the sheet is not covered in rings, and a link to a quote on it shows the quote
  expect(boxes(at(null))).toEqual([])
  expect(boxes(at('p:6.3', { d: 'e301', p: 1, q: 'L1', r: [[1, 1, 1, 1]] }))).toEqual(['box dark'])
})
