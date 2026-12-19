// bun test injects describe/test/expect as globals; declared here so the app tsconfig (no bun types) stays clean.
declare const describe: (name: string, fn: () => void) => void
declare const test: (name: string, fn: () => void) => void
declare const expect: (v: unknown) => { toBe(x: unknown): void; toEqual(x: unknown): void; toBeNull(): void; toBeUndefined(): void }
import { computeCalc } from './calc'
import { emptyProj } from '../state/store'
import type { Doc, Flag, Krav, Post, ProjectBundle } from '../types/bundle'
import type { FileCheck } from '../app/reading'
import {
  FIELD_FILL, anbudLists, assumedNote, assumedPosts, fieldFill, formQuestions, assumedPct, hasCoverage, homePath, kravKey, kravOpen, leftOutNote, machineRead, needsLine, noSourceText, optionOnly, origin, readFacts, readHeadline, unreadNote,
  internalChecks, noOpenText, reviewReason, screenShown, sectionUnknown, segOrigin, shown, signCount, signText, sourceLabel, statusOf, tabShown, unknownPosts, unknownQty, unknownText,
} from './truth'

const post = (o: Partial<Post> & Pick<Post, 'nr'>): Post => ({ sec: '1', name: o.nr, q: 1, unit: 'st', t: 1, lvl: 'B', refs: [], ...o })
const ref = { d: 'D1', p: 1, q: 'text' }
const krav = (status: Krav['status'], posts?: string[]): Krav => ({ id: 'k', text: 't', cat: 'c', status, refs: [], posts })
const doc = (statuses: ('read' | 'none')[]): Doc => ({ id: 'D', name: 'D', short: 'D', group: 'EL', type: '', file: 'd.pdf', kind: 'pdf', view: 'page', relevant: true, pages: statuses.map((status) => ({ status, summary: '' })) })

function bundle(posts: Post[]): ProjectBundle {
  return {
    meta: { id: 'x', name: 'T', client: 'K', kind: '', deadline: '', contract: '', role: '', status: 'Klar att skicka', kpi: { label: 'st', count: 1 }, addedAt: '' },
    files: [], docs: [], sections: [{ k: '1', name: 'Ett' }], posts, settings: [], crew: { mont: 1, hoursPerWeek: 40 },
    flags: [], krav: [], checklist: [], tables: [], products: [], overview: { scopeIn: [], scopeOut: [], lead: '' },
    reading: { rows: [], steps: [], summary: [] }, fill: [], anbud: { title: 'Anbud', docTitle: '', recipient: '', sections: [], exports: [] },
    copy: {}, search: { suggest: [] },
  }
}

describe('what exists', () => {
  test('with the backend the project list, the projects and Nytt projekt exist; without it nothing is uploaded', () => {
    for (const s of ['home', 'group'] as const) { expect(screenShown(s, true)).toBe(false); expect(screenShown(s, false)).toBe(true) }
    for (const s of ['list', 'project'] as const) { expect(screenShown(s, true)).toBe(true); expect(screenShown(s, false)).toBe(true) }
    expect(screenShown('upload', true)).toBe(true)
    expect(screenShown('upload', false)).toBe(false)
    expect(homePath(true)).toBe('/projekt')
    expect(homePath(false)).toBe('/')
  })
  test('with the backend Inställningar is gone, and Inköpslista and Anbud show', () => {
    expect(tabShown('installningar', true)).toBe(false)
    expect(tabShown('installningar', false)).toBe(true)
    for (const t of ['oversikt', 'underlag', 'krav', 'moment', 'inkop', 'mangder', 'anbud']) expect(tabShown(t, true)).toBe(true)
  })
  test('with the backend no search or connectors; the save status and the card on reading a result show', () => {
    expect(shown(true)).toEqual({ search: false, connectors: false, saveStatus: true, formHead: false, howTo: true })
    expect(shown(false)).toEqual({ search: true, connectors: true, saveStatus: false, formHead: true, howTo: false })
  })
  test('a pipeline result is never ready to send', () => {
    expect(statusOf({ status: 'Klar att skicka' }, true)).toBe('Under kalkyl')
    expect(statusOf({ status: 'Klar att skicka' }, false)).toBe('Klar att skicka')
  })
})

describe('post facts', () => {
  test('source: a ref in refs or qtyRefs, or none', () => {
    expect(noSourceText(post({ nr: '1', refs: [] }), true)).toBe('Ingen källa, egen bedömning')
    expect(noSourceText(post({ nr: '1', refs: [ref] }), true)).toBeNull()
    expect(noSourceText(post({ nr: '1', refs: [], qtyRefs: [ref] }), true)).toBeNull()
    expect(noSourceText(post({ nr: '1', refs: [] }), false)).toBeNull()
  })
  test('quantity origin from the level, unknown when SM or without a quantity', () => {
    expect(origin('B', 3, true)?.label).toBe('Mängd angiven')
    expect(origin('R', 3, true)?.label).toBe('Mängd räknad')
    expect(origin('A', 3, true)?.label).toBe('Mängd antagen')
    expect(origin('A', 3, true)?.hint).toBe('Mängden är en bedömning, den står inte i underlaget')
    expect(origin('SM', null, true)?.label).toBe('Mängd okänd')
    expect(origin('SM', 4, true)?.label).toBe('Mängd okänd')
    expect(origin('A', null, true)?.label).toBe('Mängd okänd')
    expect(origin('A', undefined, true)?.label).toBe('Mängd antagen')
    for (const l of ['I', 'SC', 'SP', 'EXT'] as const) expect(origin(l, 2, true)).toBeUndefined()
    expect(origin('EXT', null, true)).toBeUndefined()
    expect(origin('A', 3, false)).toBeUndefined()
    expect(segOrigin('S', true)?.label).toBe('Mängd okänd')
    expect(segOrigin('I', true)).toBeUndefined()
  })
  test('no label says "Inte i underlaget" with the backend', () => {
    for (const l of ['B', 'R', 'A', 'SM'] as const) for (const q of [1, null]) expect(origin(l, q, true)!.label.includes('Inte i underlaget')).toBe(false)
  })
  test('an unknown quantity: no quantity or SM', () => {
    expect(unknownQty({ q: null, lvl: 'A' }, true)).toBe(true)
    expect(unknownQty({ q: 2, lvl: 'SM' }, true)).toBe(true)
    expect(unknownQty({ q: 2, lvl: 'A' }, true)).toBe(false)
    expect(unknownQty({ q: null, lvl: 'SM' }, false)).toBe(false)
  })
})

describe('requirements', () => {
  test('review follows exact IDs, distinguishing a missing purchase from work sharing its post', () => {
    const b = bundle([])
    const row = krav('kalkyl', ['1.1'])
    expect(reviewReason(b.qualityReview, row)).toBeNull()
    b.qualityReview = { unresolved: { k: 'purchase', m: 'purchase', o: 'outside', u: 'unassigned' }, missingMaterials: { '1.1': ['m'] }, unresolvedTallies: 0, undocumentedAssumptions: 0, assumedPurchases: 0 }
    expect(reviewReason(b.qualityReview, row)).toBe('Postens inköp behöver kontrolleras. Arbetstid kan redan ingå.')
    expect(reviewReason(b.qualityReview, { ...row, id: 'm' })).toBe('Materialkravet saknar en styrkt koppling till en inköpsrad med mängd.')
    expect(reviewReason(b.qualityReview, { ...row, id: 'o' })).toBe('Posten ligger utanför totalen. Kontrollera om den ska ingå.')
    expect(reviewReason(b.qualityReview, { ...row, id: 'u' })).toBe('Kravet saknar både kalkylpost och motiverat undantag.')
    expect(reviewReason(b.qualityReview, { ...row, id: 'm2' })).toBeNull()
  })
  test('no linked post reads "utan"; a question with posts is a question; a linked calc krav is kopplad', () => {
    expect(kravKey(krav('kalkyl'), true)).toBe('utan')
    expect(kravKey(krav('fraga', []), true)).toBe('utan')
    expect(kravKey(krav('fraga', ['1.1']), true)).toBe('fraga')
    expect(kravKey(krav('kalkyl', ['1.1']), true)).toBe('kalkyl')
    expect(kravKey(krav('ej'), true)).toBe('ej')
    expect(kravKey(krav('info', ['1.1']), true)).toBe('info')
  })
  test('never "utan" with linked posts', () => {
    for (const s of ['kalkyl', 'fraga', 'info', 'ej'] as const) expect(kravKey(krav(s, ['1']), true) === 'utan').toBe(false)
  })
  test('without the backend every fraga reads "utan", as designed', () => {
    expect(kravKey(krav('fraga', ['1.1']), false)).toBe('utan')
    expect(kravKey(krav('kalkyl'), false)).toBe('kalkyl')
  })
  test('open krav: without a post, or a question', () => {
    expect(kravOpen(krav('fraga', ['1']), true)).toBe(true)
    expect(kravOpen(krav('kalkyl'), true)).toBe(true)
    expect(kravOpen(krav('kalkyl', ['1']), true)).toBe(false)
    expect(kravOpen(krav('info'), true)).toBe(false)
  })
  test('a condition or another kind no post has to take never lacks a line, whatever its status', () => {
    for (const cat of ['villkor', 'huvudentreprenör', 'annans', 'produktdata', 'ritningsnot']) {
      for (const status of ['kalkyl', 'fraga', 'info', 'ej'] as const) {
        const k = { ...krav(status, []), cat }
        expect(needsLine(k)).toBe(false)
        expect(kravKey(k, true) === 'utan').toBe(false)
        expect(kravOpen(k, true)).toBe(false)
      }
    }
    // work, material and a kind the table does not know must still be taken by a post
    for (const cat of ['arbete', 'material', 'Utförande']) expect(kravKey({ ...krav('kalkyl'), cat }, true)).toBe('utan')
  })
  test('the sign-off count is of the rows on the list', () => {
    const rows = [{ id: 'K1' }, { id: 'K2' }, { id: 'K3' }]
    const c = signCount(rows, { K1: { ok: true }, K2: { ok: false, text: 'Kabel saknas' }, K9: { ok: true } })
    expect(c).toEqual({ rows: 3, signed: 2, wrong: 1 })
    expect(signText(c)).toBe('Signerade 2 av 3 rader · 1 stämmer inte')
    expect(signText(signCount(rows))).toBe('Signerade 0 av 3 rader')
  })
})

describe('Anbud', () => {
  const flag = (id: string, kind: Flag['kind'], title: string): Flag => ({ id, kind, title, desc: '', refs: [ref], posts: [] })
  const sels = (b: Pick<ProjectBundle, 'flags' | 'krav'>, live: boolean) => { const l = anbudLists(b, live); return { fragor: l.fragor.map((x) => x.sel), forbehall: l.forbehall.map((x) => x.sel) } }
  test('missing and disagreeing are questions, a note is a reservation, by kind alone', () => {
    // the words say the opposite of the kind: the kind decides
    const flags = [flag('F1', 'saknas', 'Förbehåll: ritning saknas'), flag('F2', 'motstrid', 'Vi förutsätter 11 kW'), flag('F3', 'notering', 'Fråga beställaren om skyltning?')]
    expect(sels({ flags, krav: [] }, true)).toEqual({ fragor: ['f:F1', 'f:F2'], forbehall: ['f:F3'] })
  })
  test('code\'s count beside the reading\'s is no question for the client: the estimator settles it on the drawing', () => {
    const flags = [flag('count-4.12', 'motstrid', '4.12 Armatur: koden räknar 5, läsningen har 6 st'), flag('F2', 'motstrid', 'Två typer')]
    expect(sels({ flags, krav: [] }, true)).toEqual({ fragor: ['f:F2'], forbehall: [] })
  })
  test('internal checks stay with the estimator and never become bid reservations or client questions', () => {
    const flags = [
      { ...flag('closing-1', 'motstrid', 'Antal behöver kontrolleras'), internal: true },
      { ...flag('price-K2', 'notering', 'Ska K2 prissättas?'), internal: true },
      { ...flag('checkbox-1-27', 'notering', 'Ska rutan markeras?'), internal: true },
      flag('F3', 'notering', 'Undantag'),
    ]
    expect(sels({ flags, krav: [] }, true)).toEqual({ fragor: [], forbehall: ['f:F3'] })
    expect(formQuestions(flags)).toEqual([{ sel: 'f:checkbox-1-27', title: 'Ska rutan markeras?', desc: '', refs: [ref], label: 'Internt', glyph: 'ring' }])
    expect(formQuestions([flag('checkbox-1-27', 'notering', 'Undantag')])).toEqual([])
  })
  test('workbook checks come first, in form order, and stay internal', () => {
    const checks = ['tally-1', 'closing-1', 'review-2', 'form-review-1-1', 'form-review-2-1-'].map((id) => ({ ...flag(id, 'notering', id), internal: true }))
    const flags = [...checks, flag('F3', 'notering', 'Undantag')]
    expect(internalChecks(flags).map((f) => f.id)).toEqual(['form-review-1-1', 'form-review-2-1-', 'review-2', 'closing-1', 'tally-1'])
    expect(flags[0].id).toBe('tally-1')
    expect(sels({ flags, krav: [] }, true)).toEqual({ fragor: [], forbehall: ['f:F3'] })
    expect(formQuestions(flags)).toEqual([])
  })
  test('a requirement is a question when it reads as one, with a linked post', () => {
    const k = (id: string, status: Krav['status'], posts?: string[]): Krav => ({ ...krav(status, posts), id })
    const b = { flags: [], krav: [k('K1', 'fraga', ['1.1']), k('K2', 'fraga'), k('K3', 'kalkyl', ['1.1']), k('K4', 'info')] }
    expect(sels(b, true)).toEqual({ fragor: ['k:K1'], forbehall: [] })
    expect(anbudLists(b, true).fragor[0]).toEqual({ sel: 'k:K1', label: 'Leveranskrav', glyph: 'half', title: 't', refs: [] })
  })
  test('a form field is filled from the tender only as the pipeline filled it, and every other field is yours', () => {
    expect(fieldFill({ kind: 'readonly' }, true)).toBe('tender')
    for (const kind of ['price', 'pct', 'number', 'text'] as const) expect(fieldFill({ kind }, true)).toBe('you')
    expect([FIELD_FILL.tender, FIELD_FILL.you]).toEqual(['Ifyllt ur underlaget', 'Du fyller i'])
    // without the backend the designed form claims nothing about who fills it
    expect(fieldFill({ kind: 'readonly' }, false)).toBeNull()
  })
})

describe('the reading receipt', () => {
  const counted = (d: Doc, i: number): Doc => ({ ...d, pages: d.pages.map((p, n) => (n === i ? { ...p, duplicateOf: { d: 'D', p: 1 } } : { ...p, lines: 3, used: 1, by: { posts: 1, krav: 0, flags: 0, other: 0 }, open: [] })) })
  test('page by page only when code counted every page', () => {
    expect(hasCoverage({ docs: [counted(doc(['read', 'read']), 1), counted(doc(['none']), -1)] })).toBe(true)
    expect(hasCoverage({ docs: [counted(doc(['read', 'read']), 1), doc(['read'])] })).toBe(false)
    expect(hasCoverage({ docs: [doc(['read'])] })).toBe(false)
    expect(hasCoverage({ docs: [] })).toBe(false)
  })
})

describe('a page read from its picture', () => {
  const m = { docs: { D1: { pages: 3, ar: [1.4, 1.4, 1.4], lines: true, ocr: [2] }, D2: { pages: 1, ar: [1.4], lines: true } } }
  test('says its text is machine-read, only on that page', () => {
    expect(machineRead(m, 'D1', 2)).toBe('Sidan är en bild och texten är maskinläst, så ett tecken kan vara fel.')
    expect(machineRead(m, 'D1', 1)).toBeNull()
    expect(machineRead(m, 'D2', 1)).toBeNull()
    expect(machineRead(m, 'D9', 2)).toBeNull()
  })
})

describe('headline numbers', () => {
  const b = { docs: [doc(['read', 'none', 'read']), doc(['read'])], unrendered: [{ label: 'DWG', files: 7, note: '' }] }
  test('pages read, pages without text, files not read', () => {
    expect(readFacts(b, null)).toEqual({ read: 3, noText: 1, unreadFiles: 7, unreadKinds: 'DWG' })
    expect(readHeadline(b, null, true)).toEqual({ n: 3, unit: 'sidor lästa', noText: '1 sida utan text', unread: '7 filer inte lästa (DWG)' })
    expect(readHeadline({ docs: [doc(['read'])], unrendered: [{ label: 'DWG', files: 1, note: '' }] }, null, true)).toEqual({ n: 1, unit: 'sida läst', noText: null, unread: '1 fil inte läst (DWG)' })
    expect(readHeadline({ docs: [doc(['read'])] }, null, true)?.unread).toBeNull()
    expect(readHeadline(b, null, false)).toBeNull()
  })

  const check: FileCheck[] = [
    { name: 'Beskrivning.pdf', bytes: 9, kind: 'pdf', pages: 3 },
    { name: 'Ritningar.zip/E-20-1.dwg', bytes: 9, kind: 'unread', pages: 0, reason: 'dwg' },
    { name: 'Ritningar.zip/E-20-2.dwg', bytes: 9, kind: 'unread', pages: 0, reason: 'dwg' },
    { name: 'kopia/Beskrivning.pdf', bytes: 9, kind: 'duplicate', pages: 0, duplicate_of: 'Beskrivning.pdf' },
  ]
  test('the files the file check did not read count, by their extension', () => {
    expect(readHeadline({ docs: [doc(['read'])] }, check, true)?.unread).toBe('2 filer inte lästa (DWG)')
    const picture = { label: 'TIF, bild 2 och följande', files: 1, note: '' }
    expect(readHeadline({ docs: [doc(['read'])], unrendered: [picture] }, [...check, { name: 'Gammal', bytes: 9, kind: 'unread', pages: 0, reason: 'type' }], true)?.unread)
      .toBe('4 filer inte lästa (DWG, TIF, bild 2 och följande)')
  })
  test('beside the hours total, the drawings or files that were not read', () => {
    expect(unreadNote(check, true)).toBe('utan 2 ritningar som inte kunde läsas')
    expect(unreadNote(check.slice(0, 2), true)).toBe('utan 1 ritning som inte kunde läsas')
    expect(unreadNote([...check, { name: 'Trasig.pdf', bytes: 9, kind: 'unread', pages: 0, reason: 'broken' }], true)).toBe('utan 3 filer som inte kunde läsas')
    expect(unreadNote(check.slice(0, 1), true)).toBeNull()
    expect(unreadNote(null, true)).toBeNull()
    expect(unreadNote(check, false)).toBeNull()
  })

  const posts = [
    post({ nr: '1', q: 10, t: 1, lvl: 'B', refs: [ref] }),
    post({ nr: '2', q: 30, t: 1, lvl: 'A' }),
    post({ nr: '3', q: null, t: 1, lvl: 'SM' }),
    post({ nr: '4', q: null, t: 1, lvl: 'A' }),
    post({ nr: '5', q: null, t: 1, lvl: 'SM', outside: true }),
    post({ nr: '6', q: null, t: 1, lvl: 'EXT' }),
  ]
  const bb = bundle(posts)
  const calc = computeCalc(bb, emptyProj())
  test('the total leaves out the posts of unknown quantity, not options or EXT', () => {
    expect(calc.total).toBe(40)
    expect(unknownPosts(bb, calc, true)).toEqual(['3', '4'])
    expect(leftOutNote(bb, calc, true)).toBe('utan 2 poster med okänd mängd')
    expect(unknownText(1, true)).toBe('1 post med okänd mängd')
    expect(leftOutNote(bundle(posts.slice(0, 2)), computeCalc(bundle(posts.slice(0, 2)), emptyProj()), true)).toBeNull()
  })
  test('an estimator quantity makes it known', () => {
    const c = computeCalc(bb, { ...emptyProj(), overrides: { '3': { q: 2 }, '4': { q: 1 } } })
    expect(unknownPosts(bb, c, true)).toEqual([])
  })
  test('share of hours on assumed quantities, and the posts that carry them', () => {
    expect(assumedPosts(bb, calc)).toEqual(['2'])
    expect(assumedPct(bb, calc)).toBe(75)
    expect(assumedNote(bb, calc, true)).toBe('75 % av timmarna bygger på antagna mängder · 1 post')
    const sm = bundle([post({ nr: '1', q: null, lvl: 'SM' })])
    expect(assumedPct(sm, computeCalc(sm, emptyProj()))).toBeNull()
  })
  test('a result with only stated or counted quantities says nothing of assumed ones', () => {
    const stated = bundle([post({ nr: '1', q: 10, lvl: 'B', refs: [ref] }), post({ nr: '2', q: 5, lvl: 'R', refs: [ref] })])
    const c = computeCalc(stated, emptyProj())
    expect(assumedPosts(stated, c)).toEqual([])
    expect(assumedNote(stated, c, true)).toBeNull()
  })
  test('a stated percentage of an assumed base keeps its own level in the displayed share', () => {
    const b = bundle([
      post({ nr: '1', q: 10, lvl: 'A' }),
      post({ nr: '2', pctOf: { posts: ['1'], label: 'Påslag' }, unit: '%', t: 0.25, lvl: 'B' }),
    ])
    b.qualityReview = { unresolved: {}, missingMaterials: {}, unresolvedTallies: 0, undocumentedAssumptions: 1, assumedPurchases: 2 }
    const c = computeCalc(b, emptyProj())
    expect(c.seg.B).toBe(2.5)
    expect(c.seg.A).toBe(10)
    expect(assumedNote(b, c, true)).toBe('80 % av timmarna ligger på 1 post med antagen mängd eller procentsats')
  })
  test('an assumed post of no hours, an option or one the estimator set does not count; a small share reads 1 %', () => {
    const b2 = bundle([
      post({ nr: '1', q: 1000, lvl: 'B', refs: [ref] }),
      post({ nr: '2', q: 2, lvl: 'A' }),
      post({ nr: '3', q: 0, lvl: 'A' }),
      post({ nr: '4', q: 50, lvl: 'A', outside: true }),
      post({ nr: '5', q: 40, lvl: 'A' }),
    ])
    const c = computeCalc(b2, { ...emptyProj(), overrides: { '5': { q: 40 } } })
    expect(assumedPosts(b2, c)).toEqual(['2'])
    expect(assumedNote(b2, c, true)).toBe('1 % av timmarna bygger på antagna mängder · 1 post')
  })
  test('a time the estimator set keeps the quantity assumed in the share, the bar and the label; a quantity set takes it out', () => {
    const b2 = bundle([post({ nr: '1', q: 10, lvl: 'B', refs: [ref] }), post({ nr: '2', q: 10, lvl: 'A' }), post({ nr: '3', q: 10, lvl: 'A' })])
    const c = computeCalc(b2, { ...emptyProj(), overrides: { '2': { t: 3 }, '3': { q: 10 } } })
    expect(assumedPosts(b2, c)).toEqual(['2'])
    expect(assumedNote(b2, c, true)).toBe('60 % av timmarna bygger på antagna mängder · 1 post')
    expect(c.seg.A).toBe(assumedPosts(b2, c).reduce((s, nr) => s + c.posts[nr].h, 0))
    expect(origin(c.posts['2'].lvl, c.posts['2'].q, true)?.label).toBe('Mängd antagen')
  })
  test('without the backend the totals carry no note, and the SM posts are the missing ones', () => {
    expect(leftOutNote(bb, calc, false)).toBeNull()
    expect(assumedNote(bb, calc, false)).toBeNull()
    expect(unknownPosts(bb, calc, false)).toEqual(calc.missing)
    expect(unknownText(2, false)).toBe('2 poster saknar mängd')
  })
})

describe('a moment with only unknown quantities', () => {
  const posts = [post({ nr: '1.1', q: null, lvl: 'SM' }), post({ nr: '1.2', q: null, lvl: 'SM', outside: true })]
  test('shows no hours with the backend, and its own hours without', () => {
    const b = bundle(posts)
    const calc = computeCalc(b, emptyProj(), {})
    expect(sectionUnknown(b.posts, calc, true)).toBe(true)
    expect(sectionUnknown(b.posts, calc, false)).toBe(false)
  })
  test('one known post gives the moment hours', () => {
    const b = bundle([...posts, post({ nr: '1.3', q: 2 })])
    expect(sectionUnknown(b.posts, computeCalc(b, emptyProj(), {}), true)).toBe(false)
  })
})

describe('words that would claim too much', () => {
  test('a list row with nothing open is not called done with the backend', () => {
    expect(noOpenText(true)).toBe('Inga öppna punkter')
    expect(noOpenText(false)).toBe('Klart')
  })
  test('the row over a post\'s source chips is called a source with the backend', () => {
    expect(sourceLabel(true)).toBe('Källa')
    expect(sourceLabel(false)).toBe('Leveranskravet')
  })
})

describe('Inköpslista', () => {
  test('a product is an option only when every post it names is outside the total', () => {
    const posts = [post({ nr: '1' }), post({ nr: '2', outside: true }), post({ nr: '3', outside: true })]
    expect(optionOnly({ posts: ['2', '3'] }, posts)).toBe(true)
    expect(optionOnly({ posts: ['1', '2'] }, posts)).toBe(false)
    expect(optionOnly({ posts: [] }, posts)).toBe(false)
    expect(optionOnly({ posts: ['9'] }, posts)).toBe(false)
  })
})
