// bun test src/project/Kallpanel/private.test.tsx
// The Källpanel, the Moment row and Underlag, drawn to HTML with an invented project, as a run this browser keeps and
// as a private reading. On a private reading the estimator changes quantities alone, and only the cited pages
// are kept (api/review.py, cited).
// @ts-ignore bun:test types are not installed for the app tsconfig
import { expect, test } from 'bun:test'
import { renderToString } from 'react-dom/server'
import { MemoryRouter } from 'react-router'
import type { ReactNode } from 'react'
import { invented, withCounts } from '../invented'
import { computeCalc } from '../../lib/calc'
import { emptyProj } from '../../state/store'
import { stepPage } from '../../viewers/pageIndex'
import type { Post, ProjectBundle, Ref } from '../../types/bundle'
import { distinctPlaces } from '../../lib/refs'
import type { Cited, Review } from '../../types/review'
import { ProjectContext, type ProjectCtx } from '../context'
import { ContextCard } from './ContextCard'
import { SourceViewer } from './SourceViewer'
import Inkop from '../tabs/Inkop'
import Underlag from '../tabs/Underlag'
import { PostRow } from '../tabs/parts/mo-row'
import { GuideMark } from '../tabs/parts/an-ui'


/** A private reading that cites pages 2 and 5 of El. */
const CITED = [2, 5]
const review = { role: 'editor', posts: [], history: [], sources: CITED.map((p) => ({ d: 'el', p, q: '', line: 0, endLine: 0, name: '', boxes: [], ar: 1.414, ocr: false }) as Cited) } as unknown as Review

function draw(node: ReactNode, b: ProjectBundle, own: Partial<ProjectCtx> = {}) {
  const st = emptyProj()
  const ctx: ProjectCtx = {
    id: b.meta.id, b, m: { id: b.meta.id, docs: {} }, files: null, st, calc: computeCalc(b, st),
    doc: (d) => b.docs.find((x) => x.id === d), sel: null, select: () => {}, fold: () => {}, target: null, openRef: () => {},
    review: null, edits: 'all', correct: () => {}, reload: async () => {}, saved: async () => null, ...own,
  }
  return renderToString(<MemoryRouter><ProjectContext.Provider value={ctx}>{node}</ProjectContext.Provider></MemoryRouter>)
}

test('a post with no time offers a time estimate only where the time can be changed', () => {
  const p = invented.posts.find((x) => x.unit === 'st' && x.t > 0)!
  const b = { ...invented, posts: invented.posts.map((x) => (x.nr === p.nr ? { ...x, t: 0 } : x)) }
  const card = (own: Partial<ProjectCtx>) => draw(<ContextCard sel={`p:${p.nr}`} shown={null} onPulse={() => {}} sectionRefs={[]} />, b, own)
  expect(card({})).toContain('Lägg till tidsuppskattning')
  expect(card({ review, edits: 'quantity' })).not.toContain('Lägg till tidsuppskattning')
  expect(card({ review, edits: 'quantity' })).toContain('Ej beräknad')
})

test('on a private reading the arrows move between the cited pages, and on a kept run between all pages', () => {
  const at = (p: number, own: Partial<ProjectCtx>) => {
    const shown: Ref = { d: 'el', p }
    const html = draw(<SourceViewer shown={shown} refs={[]} mode="narrow" pulse={false} />, invented, own)
    return ['Föregående sida', 'Nästa sida'].map((name) => !new RegExp(`<button[^>]*disabled=""[^>]*aria-label="${name}"`).test(html))
  }
  expect(at(2, { review })).toEqual([false, true])
  expect(at(5, { review })).toEqual([true, false])
  expect(at(5, {})).toEqual([true, true])
  expect([stepPage(CITED, 33, 2, 1), stepPage(CITED, 33, 5, -1), stepPage(CITED, 33, 5, 1)]).toEqual([5, 2, null])
  expect([stepPage(null, 33, 5, 1), stepPage(null, 33, 1, -1)]).toEqual([6, null])
})

test('on a private reading a document opens at a cited page, and one with none does not open', () => {
  const head = (html: string, d: string) => html.match(new RegExp(`<button[^>]*data-testid="ul-doc-${d}"[^>]*>`))?.[0] ?? ''
  const priv = draw(<Underlag />, invented, { review, edits: 'quantity' })
  expect(head(priv, 'el')).not.toContain('disabled')
  expect(head(priv, 'af')).toContain('disabled')
  expect(head(draw(<Underlag />, invented), 'af')).not.toContain('disabled')
})

const card = (sel: string, b: ProjectBundle = invented, own: Partial<ProjectCtx> = {}) =>
  draw(<ContextCard sel={sel} shown={null} onPulse={() => {}} sectionRefs={[]} />, b, own)

test("the Källpanel's Mängd takes a number from someone who can change it; a viewer sees the figure only", () => {
  const p = invented.posts.find((x) => x.nr === '1.3')!
  const rv = { ...review, history: [], posts: [{ nr: '1.3', included: true, q: p.q, original: p.q, whole: true }] } as unknown as Review
  const field = 'aria-label="Mängd för 1.3"'
  expect(card('p:1.3')).toContain(field)
  expect(card('p:1.3', invented, { review: rv, edits: 'quantity' })).toContain(field)
  const viewer = card('p:1.3', invented, { review: rv, edits: 'none' })
  expect(viewer).not.toContain(field)
  expect(viewer).not.toContain('<input')
  expect(viewer).toContain('>Mängd<')
  expect(viewer).toMatch(/data-testid="qty-1.3"[^>]*>82</)
})

test('no quote of the tender shows on a Moment row, in the Källpanel or in a tooltip (D63)', () => {
  const QUOTE = '[belopp maskerat] ur underlaget'
  const b = { ...invented, posts: invented.posts.map((x) => (x.nr === '1.3' ? { ...x, refs: x.refs.map((r) => ({ ...r, q: QUOTE })) } : x)) }
  const p = b.posts.find((x) => x.nr === '1.3')!
  for (const html of [
    draw(<PostRow p={p} selected />, b, { sel: 'p:1.3' }),
    card('p:1.3', b),
    draw(<GuideMark sel="p:1.3" why={{ d: 'el', p: 2, q: QUOTE }} />, b),
  ]) expect(html).not.toContain('[belopp maskerat]')
})

test('a section card names what is missing only when something is', () => {
  const html = card('s:1')
  expect(html).toContain('bekräftade eller räknade')
  expect(html).not.toContain('saknas.')
  const b = { ...invented, posts: invented.posts.map((x) => (x.nr === '1.3' ? { ...x, lvl: 'SM' as const, q: null } : x)) }
  expect(card('s:1', b)).toContain(', 1 saknas')
})

test("the reading's sentences about its own checks show on no card: a post, a product or a table row", () => {
  const S = 'Antalet kunde inte bekräftas genom en oberoende räkning.'
  const t = invented.tables[0], r = t.rows[0], prod = invented.products[0]
  const b = {
    ...invented,
    posts: invented.posts.map((x) => (x.nr === '1.3' ? { ...x, quantityReason: S } : x)),
    products: invented.products.map((x) => (x.id === prod.id ? { ...x, quantityReason: S } : x)),
    tables: invented.tables.map((x) => (x.id === t.id ? { ...x, rows: x.rows.map((y) => (y.id === r.id ? { ...y, quantityReason: S } : y)) } : x)),
  }
  for (const sel of ['p:1.3', `prod:${prod.id}`, `row:${t.id}:${r.id}`]) expect(card(sel, b)).not.toContain(S)
})

test('a post with no page in the tender says so with the red X, as other items do', () => {
  const NONE = 'Ingen sida i underlaget är kopplad hit.'
  expect(card('p:2.6')).toContain(NONE)
  expect(card('p:1.3')).not.toContain(NONE)
})

test('the Källpanel tags a question by its number in Frågor och risker and an offer note as a risk, on its card and the post', () => {
  expect(card('f:f3')).toMatch(/>Fråga 3</)
  expect(card('f:f3')).not.toContain('Går isär')
  const html = card('f:f8')
  expect(html).toMatch(/>Risk</)
  expect(html).not.toContain('Notering')
  // post 5.1 is linked to f8 and to a question
  const post = card('p:5.1')
  expect(post).toMatch(/>Risk</)
  expect(post).toMatch(/>Fråga \d+</)
  expect(post).not.toMatch(/>(Notering|Går isär)</)
  // an internal check is in neither list: it keeps its kind, on its card and under Noteringar on the post
  const b = { ...invented, flags: invented.flags.map((f) => (f.id === 'f8' ? { ...f, internal: true } : f)) }
  expect(card('f:f8', b)).toMatch(/>Notering</)
  expect(card('p:5.1', b)).toMatch(/Frågor och risker som rör posten<.*>Fråga \d+<.*Noteringar<.*>Notering</)
  // a private reading shows only what the reference design has: no heading for internal checks
  const priv = card('p:5.1', b, { review, edits: 'quantity' })
  expect(priv).toContain('Frågor och risker som rör posten')
  expect(priv).not.toContain('Noteringar')
})

test('a post outside the hours has no time box', () => {
  expect(invented.posts.find((x) => x.nr === '7.2')).toMatchObject({ lvl: 'EXT', t: 0 })
  expect(card('p:7.2')).not.toContain('Ej beräknad')
})

test("a post's basis that is only a row of the shared table shows nowhere on its card; other text shows", () => {
  const shared = { id: 'shared', title: 'Delat', cols: [{ k: 'what', label: 'Vad' }], rows: [{ id: 'S3', cells: { what: 'En styrenhet' } }] }
  const b = { ...invented, tables: [...invented.tables, shared], posts: invented.posts.map((x) => (x.nr === '1.1' ? { ...x, basis: 'S3' } : x)) }
  expect(card('p:1.1', b)).not.toMatch(/>S3</)
  expect(card('p:1.2', b)).toContain('Bedömt: sex timmar per lägenhet.')
})

test('an assumed quantity says what estim counted with and why (reference design §19)', () => {
  const html = card('p:6.3')
  expect(html).toContain('estim har räknat med 60 st. Cirka 15 armaturer per trapphus.')
  expect(html).not.toContain('30–100')
})

test('a count from a drawing shows the drawing as a page chip under Antalet, with no count line or button of its own', () => {
  const b = { ...invented, posts: invented.posts.map((x) => (x.nr === '6.3' ? { ...x, lvl: 'R' as const, estimate: undefined, qtyRefs: [{ d: 'e301', p: 1 }] } : x)) }
  const html = card('p:6.3', b)
  const antalet = html.slice(html.indexOf('>Antalet<'))
  expect(antalet).toMatch(/<button[^>]*>E-3-01</)
  expect(html).not.toContain('Visa på ritningen')
  expect(html).not.toContain('Räknat ur ritningen')
})

test('an assumed quantity nobody changed offers Bekräfta to whoever may change it, and to nobody else (reference design §19)', () => {
  const p = invented.posts.find((x) => x.nr === '6.3')!
  const at = (own: Partial<Review['posts'][number]>) => ({ ...review, posts: [{ ...p, included: true, corrected: false, whole: true, original: p.q, missing: false, h: 0, ...own }] }) as unknown as Review
  const BUTTON = 'Bekräfta 60 st', AFTER = 'eller ändra mängden nedan'
  expect(card('p:6.3', invented, { review: at({}), edits: 'quantity' })).toContain(BUTTON)
  expect(card('p:6.3', invented, { review: at({}), edits: 'quantity' })).toContain(AFTER)
  expect(card('p:6.3')).toContain(BUTTON) // a run this browser keeps
  expect(card('p:6.3', invented, { review: at({}), edits: 'none' })).not.toContain(BUTTON)
  expect(card('p:6.3', invented, { review: at({ corrected: true }), edits: 'quantity' })).not.toContain('Bekräfta')
  expect(card('p:1.3', invented, { review: at({ nr: '1.3', lvl: 'B' }), edits: 'quantity' })).not.toContain('Bekräfta')
  // a share has no Mängd to confirm: its figure is the base it is a share of
  for (const nr of ['2.8', '10.1']) expect(card(`p:${nr}`)).not.toContain('Bekräfta')
  // a figure the server takes for no post, zero or a decimal on a whole unit, offers nothing to confirm
  expect(card('p:2.6', invented, { review: at({ nr: '2.6', q: 0, unit: 'rum' }), edits: 'quantity' })).not.toContain('Bekräfta')
  expect(card('p:6.3', invented, { review: at({ q: 2.5 }), edits: 'quantity' })).not.toContain('Bekräfta')
})

test("what the drawings print stands under the post's own number, with a chip for each sheet, and Bekräfta takes it only where the reading's own list agrees", () => {
  const p = invented.posts.find((x) => x.nr === '6.3')!
  const own = { review: { ...review, posts: [{ ...p, included: true, corrected: false, whole: true, original: p.q }] } as unknown as Review, edits: 'quantity' as const }
  const labels = { A1p: { 'el:2': 40, 'el:5': 1 }, A7t: { 'el:2': 30 } }
  const texts = (html: string) => [...html.split('data-testid="drawn-6.3"')[1].split('eller ändra')[0].matchAll(/>([^<>]+)</g)].map((m) => m[1])
  const SHOWN = ['Ritningen visar 71 st', 'El s. 2 · 70 st', 'El s. 5 · 1 st', 'El s. 7 · –']
  const agreed = card('p:6.3', withCounts({ 6.3: { taken: true, labels, none: 'el:7' } }), own)
  expect(agreed).toContain('estim har räknat med 60 st.')
  expect(texts(agreed)).toEqual([...SHOWN, 'Bekräfta 71 st'])
  expect(texts(card('p:6.3', withCounts({ 6.3: { taken: false, labels, none: 'el:7' } }), own))).toEqual([...SHOWN, 'Bekräfta 60 st'])
  expect(card('p:6.3', invented, own)).not.toContain('Ritningen visar')
})

test("a private reading's product card links to no internal check of the reading; a run this browser keeps still does", () => {
  const prod = invented.products.find((x) => x.id === 'L1')!
  const supply = { id: 'supply-L1', kind: 'saknas', internal: true, title: 'Inköpsrad L1. Leveransansvaret är oklart.', desc: '', refs: [], posts: prod.posts }
  const b = { ...invented, qualityReview: {}, flags: [...invented.flags, supply] } as unknown as ProjectBundle
  const LINK = 'Kontrollera leveransansvaret'
  expect(card('prod:L1', b)).toContain(LINK)
  expect(card('prod:L1', b, { review, edits: 'quantity' })).not.toContain(LINK)
})

test('a requirement of no post of its own reads in the Källpanel as the list says it', () => {
  const k = invented.krav.find((x) => x.status === 'ej' && !x.why)!
  const html = card(`k:${k.id}`)
  expect(html).toContain('Ingen egen post')
  expect(html).not.toContain('Annan entreprenad')
})

test('an empty purchase list shows its card head and no sentence of its own', () => {
  const html = draw(<Inkop />, { ...invented, products: [] })
  expect(html).toContain('Vad behöver köpas in')
  expect(html).not.toContain('Läsningen tog inte fram några produkter.')
})

/** The part of html from the first a to the first z after it. */
const between = (html: string, a: string, z: string) => { const i = html.indexOf(a); return html.slice(i, html.indexOf(z, i)) }
const chipCount = (html: string) => html.split('aria-pressed').length - 1

test("a post's Leveranskravet shows its text pages, and Antalet the pages its quantity rests on by level (reference design §19)", () => {
  // an assumed quantity: a drawing is not a text page, and nothing in the tender states the count
  const b = { ...invented, posts: invented.posts.map((x) => (x.nr === '6.3' ? { ...x, refs: [...x.refs, { d: 'e301', p: 1 }] } : x)) }
  const a = card('p:6.3', b)
  expect(between(a, '>Leveranskravet<', '>Antalet<')).toContain('>El s. 12<')
  expect(between(a, '>Leveranskravet<', '>Antalet<')).not.toContain('>E-3-01<')
  expect(chipCount(between(a, '>Antalet<', '>Tiden<'))).toEqual(0)
  // a count from a list: the list, four pages at most
  const r = between(card('p:2.1'), '>Antalet<', '>Tiden<')
  expect(r).toContain('>Lägenhetsförteckning<')
  expect(chipCount(r) <= 4).toEqual(true)
  // a stated quantity: the text pages
  expect(between(card('p:1.3'), '>Antalet<', '>Tiden<')).toContain('>El s. 24<')
})

/** Each page a post has a source on: where its quantity is stated or counted, and its requirement. */
const sourcesOf = (p: Post) => distinctPlaces([...(p.qtyRefs ?? []), ...p.refs])
/** The project with 6.3 counted on a drawing no requirement quotes, and 6.1 on one its requirement quotes too. */
const counted = { ...invented, posts: invented.posts.map((x) => (x.nr === '6.3' ? { ...x, qtyRefs: [{ d: 'e301', p: 1 }] } : x.nr === '6.1' ? { ...x, refs: [{ d: 'e301', p: 1, q: 'L1' }], qtyRefs: [{ d: 'e301', p: 1 }] } : x)) }
/** A post's card, as the post reads or after its quantity is changed. */
const postCard = (b: ProjectBundle, p: Post, shown: Ref | null = null, changed = false) => {
  const st = { ...emptyProj(), overrides: changed ? { [p.nr]: { q: 7 } } : {} }
  return draw(<ContextCard sel={`p:${p.nr}`} shown={shown} onPulse={() => {}} sectionRefs={[]} />, b, { st, calc: computeCalc(b, st) })
}

test('a post card keeps a chip for every source the post has, as it reads and after its quantity is changed (CLAUDE.md, reference design §19)', () => {
  const lost = counted.posts.flatMap((p) => sourcesOf(p).flatMap((r) => [false, true]
    .filter((changed) => !postCard(counted, p, r, changed).includes('aria-pressed="true"'))
    .map((changed) => `${p.nr}${changed ? ' changed' : ''}: ${r.d} s. ${r.p}`)))
  expect(lost).toEqual([])
})

test('Leveranskravet shows the pages a post has when none of them is a text page, and a post with sources never reads as having none', () => {
  const only = (nr: string, refs: Ref[], qtyRefs?: Ref[]) => ({ ...invented, posts: invented.posts.map((x) => (x.nr === nr ? { ...x, refs, qtyRefs } : x)) })
  const lev = (html: string) => between(html, '>Leveranskravet<', '>Antalet<')
  // a requirement quoted on a drawing only
  expect(lev(card('p:6.3', only('6.3', [{ d: 'e301', p: 1 }])))).toContain('>E-3-01<')
  // no requirement page, a count from a list
  const list = invented.posts.find((x) => x.nr === '2.1')!.qtyRefs
  expect(lev(card('p:2.1', only('2.1', [], list)))).toContain('>Lägenhetsförteckning<')
  const none = ['Ingen sida kopplad', 'Ingen källa kopplad', 'Ingen sida i underlaget är kopplad hit.']
  const said = counted.posts.filter((p) => sourcesOf(p).length > 0)
    .flatMap((p) => none.filter((t) => postCard(counted, p).includes(t)).map((t) => `${p.nr}: ${t}`))
  expect(said).toEqual([])
})

test('the chips under a post card each have a name of their own, numbered in the order they show (lib/refs chipNames)', () => {
  // two files the reading gave the same short name, quoted on the same page of each
  const b = { ...invented, docs: invented.docs.map((d) => (d.id === 'af' ? { ...d, short: 'El' } : d)),
    posts: invented.posts.map((x) => (x.nr === '1.3' ? { ...x, refs: [{ d: 'af', p: 24 }, ...x.refs, { d: 'el', p: 30 }] } : x)) }
  const names = between(postCard(b, b.posts.find((x) => x.nr === '1.3')!), 'data-testid="post-refs"', '</div>').split('</svg>').slice(1).map((x) => x.slice(0, x.indexOf('</button>')))
  expect(names).toEqual(['El s. 24 · 1', 'El s. 24 · 2', 'El s. 30'])
})

test('a stated quantity shows under Antalet the text page that states it (reference design §19)', () => {
  const b = { ...invented, posts: invented.posts.map((x) => (x.nr === '1.3' ? { ...x, qtyRefs: [{ d: 'el', p: 30 }, ...(x.qtyRefs ?? [])] } : x)) }
  expect(between(card('p:1.3', b), '>Antalet<', '>Tiden<')).toContain('>El s. 30<')
})

test("Mer från samma sida lists the page's posts, questions and risks, tagged as Frågor och risker numbers them (reference design §19)", () => {
  const same = (sel: string, shown: Ref) => { const h = draw(<ContextCard sel={sel} shown={shown} onPulse={() => {}} sectionRefs={[]} />, invented); return h.slice(h.indexOf('Mer från samma sida')) }
  const title = (id: string) => invented.flags.find((f) => f.id === id)!.title
  const af17 = { d: 'af', p: 17 }
  expect(same('f:f9', af17)).toContain(`>F2</span><span class="ell" style="flex:1">${title('f2')}<`)
  expect(same('f:f2', af17)).toContain(`>R2</span><span class="ell" style="flex:1">${title('f9')}<`)
  expect(same('f:f2', af17)).toContain('>10.1 Arbetsledning och samordning<')
  // every item of the page shows, here one for each of the seven posts that quote the list
  expect(same('f:f3', { d: 'obj', p: 1 }).split('<button').length - 1).toEqual(7)
  expect(same('f:f3', { d: 'obj', p: 1 })).not.toContain('Visa ')
})

test('a post card shows no time formula; the Moment row has it (reference design §19)', () => {
  expect(card('p:1.3')).not.toContain('82 st × 9,56 h = 783,9 h')
})

test('an assumed quantity with no estimate says what estim counted with, before its basis or alone (reference design §19)', () => {
  expect(card('p:6.1')).toContain('estim har räknat med 35 st. Antaget: en armatur per trapphusplan')
  const b = { ...invented, posts: invented.posts.map((x) => (x.nr === '6.1' ? { ...x, basis: undefined } : x)) }
  expect(card('p:6.1', b)).toContain('estim har räknat med 35 st.<')
})

test('a question or a risk card shows its text and pages, and no posts (reference design §19, shot 098)', () => {
  for (const sel of ['f:f3', 'f:f8']) expect(card(sel)).not.toContain(' i kalkylen</div>')
})

test("a post's card lists the first three of its linked requirements with the number of all, and nothing for a post with none", () => {
  const linked = (n: number) => ({ ...invented, krav: Array.from({ length: n }, (_, i) => ({ id: `t${i}`, text: `Krav nummer ${i}.`, cat: 'arbete', status: 'kalkyl' as const, refs: i === 1 ? [] : [{ d: 'el', p: 4 }], posts: ['1.3'] })) })
  const seen = (html: string) => [...html.matchAll(/Krav nummer (\d)/g)].map((m) => m[1]).join('')
  const five = card('p:1.3', linked(5))
  expect(five).toMatch(/>Kopplade leveranskrav<.*?>5</)
  expect([seen(five), five.includes('Visa alla 5')]).toEqual(['012', true])
  // three fit without a button
  const three = card('p:1.3', linked(3))
  expect([seen(three), three.includes('Visa alla')]).toEqual(['012', false])
  // the one without a page says so, and only that one
  expect(three.split('Ingen sida kopplad').length - 1).toEqual(1)
  expect(card('p:1.1', linked(5))).not.toContain('Kopplade leveranskrav')
})
