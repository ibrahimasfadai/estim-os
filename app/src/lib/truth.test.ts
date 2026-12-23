// bun test injects describe/test/expect as globals; declared here so the app tsconfig (no bun types) stays clean.
declare const describe: (name: string, fn: () => void) => void
declare const test: (name: string, fn: () => void) => void
declare const expect: (v: unknown) => { toBe(x: unknown): void; toEqual(x: unknown): void; toBeNull(): void; toBeUndefined(): void }
import { resultStep } from '../app/bid'
import { reviewCalc } from './calc'
import { answered } from '../project/invented'
import type { Flag, Krav, Post, ProjectBundle } from '../types/bundle'
import type { Decision } from '../types/review'
import {
  anbudLists, assumedPosts, basisText, byColleague, kravKey, needsLine, noSourceText, optionOnly, origin,
  nextStep, sectionUnknown, unknownPosts, unknownQty, unknownText,
} from './truth'

const post = (o: Partial<Post> & Pick<Post, 'nr'>): Post => ({ sec: '1', name: o.nr, q: 1, unit: 'st', t: 1, lvl: 'B', refs: [], ...o })
const ref = { d: 'D1', p: 1, q: 'text' }
const krav = (status: Krav['status'], posts?: string[]): Krav => ({ id: 'k', text: 't', cat: 'c', status, refs: [], posts })

function bundle(posts: Post[]): ProjectBundle {
  return {
    meta: { id: 'x', name: 'T', client: 'K', kind: '', deadline: '', contract: '', role: '', status: 'Klar att skicka', kpi: { label: 'st', count: 1 }, addedAt: '' },
    files: [], docs: [], sections: [{ k: '1', name: 'Ett' }], posts, settings: [], crew: { mont: 1, hoursPerWeek: 40 },
    flags: [], krav: [], checklist: [], tables: [], products: [], overview: { scopeIn: [], scopeOut: [], lead: '' },
    reading: { rows: [], steps: [], summary: [] }, fill: [], anbud: { title: 'Anbud', docTitle: '', recipient: '', sections: [], exports: [] },
    copy: {}, search: { suggest: [] },
  }
}
const calcOf = (b: ProjectBundle, set?: Record<string, number>) => reviewCalc(b, answered(b, set))

describe('post facts', () => {
  test('source: a ref in refs or qtyRefs, or none', () => {
    expect(noSourceText(post({ nr: '1', refs: [] }))).toBe('Ingen källa kopplad')
    expect(noSourceText(post({ nr: '1', refs: [ref] }))).toBeNull()
    expect(noSourceText(post({ nr: '1', refs: [], qtyRefs: [ref] }))).toBeNull()
  })
  test('a basis that is only the id of a row of the shared table shows nothing; any other basis shows', () => {
    const tables = [{ id: 'shared', rows: [{ id: 'S1', cells: {} }] }, { id: 'counts', rows: [{ id: 'S2', cells: {} }] }]
    expect(basisText(post({ nr: '1', basis: 'S1' }), tables)).toBeNull()
    expect(basisText(post({ nr: '1', basis: 'S2' }), tables)).toBe('S2')
    expect(basisText(post({ nr: '1', basis: 'En styrenhet för alla platser' }), tables)).toBe('En styrenhet för alla platser')
    expect(basisText(post({ nr: '1', basis: 'S1' }), [])).toBe('S1')
    expect(basisText(post({ nr: '1' }), tables)).toBeNull()
  })
  test('a quantity set by you reads Satt av dig, one a colleague corrected last reads Satt av en kollega', () => {
    const fix = (nr: string, who: string, seq: number): Decision => ({ seq, at: '', who, revision: 'r', nr, before: 1, quantity: 2 })
    const review = { history: [fix('1.1', 'a@firma.se', 1), fix('1.2', 'a@firma.se', 2), fix('1.2', 'b@firma.se', 3), fix('1.3', 'b@firma.se', 4), fix('1.3', 'a@firma.se', 5)] }
    const chip = (lvl: 'I' | 'SC', nr: string) => origin(lvl, 2, byColleague(review, nr, 'a@firma.se'))
    for (const lvl of ['I', 'SC'] as const) {
      expect([chip(lvl, '1.1')?.label, chip(lvl, '1.1')?.hint]).toEqual(['Satt av dig', 'Ändrad av dig'])
      expect([chip(lvl, '1.2')?.label, chip(lvl, '1.2')?.hint]).toEqual(['Satt av en kollega', 'Ändrad av en kollega'])
      expect(chip(lvl, '1.3')?.label).toBe('Satt av dig')
    }
    expect(byColleague(review, '1.4', 'a@firma.se')).toBe(false)
  })
  test('quantity origin in the words of the prototype, Saknar mängd when SM or without a quantity', () => {
    expect(origin('B', 3)?.label).toBe('Står i underlaget')
    expect(origin('R', 3)?.label).toBe('Räknat ur ritning')
    expect(origin('A', 3)?.label).toBe('Inte i underlaget')
    expect(origin('A', 3)?.hint).toBe('Antagen av estim')
    expect(origin('SM', null)?.label).toBe('Saknar mängd')
    expect(origin('SM', 4)?.label).toBe('Saknar mängd')
    expect(origin('A', null)?.label).toBe('Saknar mängd')
    expect(origin('A', undefined)?.label).toBe('Inte i underlaget')
    for (const l of ['SP', 'EXT'] as const) expect(origin(l, 2)).toBeUndefined()
    expect(origin('EXT', null)).toBeUndefined()
  })
  test('an unknown quantity: no quantity or SM', () => {
    expect(unknownQty({ q: null, lvl: 'A' })).toBe(true)
    expect(unknownQty({ q: 2, lvl: 'SM' })).toBe(true)
    expect(unknownQty({ q: 2, lvl: 'A' })).toBe(false)
  })
})

describe('requirements', () => {
  test('no linked post reads "utan"; a question with posts is a question; a linked calc krav is kopplad', () => {
    expect(kravKey(krav('kalkyl'))).toBe('utan')
    expect(kravKey(krav('fraga', []))).toBe('utan')
    expect(kravKey(krav('fraga', ['1.1']))).toBe('fraga')
    expect(kravKey(krav('kalkyl', ['1.1']))).toBe('kalkyl')
    expect(kravKey(krav('ej'))).toBe('ej')
    expect(kravKey(krav('info', ['1.1']))).toBe('info')
  })
  test('never "utan" with linked posts', () => {
    for (const s of ['kalkyl', 'fraga', 'info', 'ej'] as const) expect(kravKey(krav(s, ['1'])) === 'utan').toBe(false)
  })
  test('a condition or another kind no post has to take never lacks a line, whatever its status', () => {
    for (const cat of ['villkor', 'huvudentreprenör', 'annans', 'produktdata', 'ritningsnot']) {
      for (const status of ['kalkyl', 'fraga', 'info', 'ej'] as const) {
        const k = { ...krav(status, []), cat }
        expect(needsLine(k)).toBe(false)
        expect(kravKey(k) === 'utan').toBe(false)
      }
    }
    // work, material and a kind the table does not know must still be taken by a post
    for (const cat of ['arbete', 'material', 'Utförande']) expect(kravKey({ ...krav('kalkyl'), cat })).toBe('utan')
  })
})

describe('questions and risks', () => {
  const flag = (id: string, kind: Flag['kind'], title: string): Flag => ({ id, kind, title, desc: '', refs: [ref], posts: [] })
  const sels = (b: Pick<ProjectBundle, 'flags' | 'krav'>) => { const l = anbudLists(b); return { fragor: l.fragor.map((x) => x.sel), forbehall: l.forbehall.map((x) => x.sel) } }
  test('missing and disagreeing are questions, a note is a reservation, by kind alone', () => {
    // the words say the opposite of the kind: the kind decides
    const flags = [flag('F1', 'saknas', 'Förbehåll: ritning saknas'), flag('F2', 'motstrid', 'Vi förutsätter 11 kW'), flag('F3', 'notering', 'Fråga beställaren om skyltning?')]
    expect(sels({ flags, krav: [] })).toEqual({ fragor: ['f:F1', 'f:F2'], forbehall: ['f:F3'] })
    // each list numbers its items from 1, and a note is a risk
    const lists = anbudLists({ flags, krav: [] })
    expect(lists.fragor.map((x) => x.n)).toEqual([1, 2])
    expect(lists.forbehall.map((x) => [x.label, x.glyph, x.n])).toEqual([['Risk', 'x', 1]])
  })
  test('code\'s count beside the reading\'s is no question for the client: the estimator settles it on the drawing', () => {
    const flags = [flag('count-4.12', 'motstrid', '4.12 Armatur: koden räknar 5, läsningen har 6 st'), flag('F2', 'motstrid', 'Två typer')]
    expect(sels({ flags, krav: [] })).toEqual({ fragor: ['f:F2'], forbehall: [] })
  })
  test('a requirement is a question when it reads as one, with a linked post', () => {
    const k = (id: string, status: Krav['status'], posts?: string[]): Krav => ({ ...krav(status, posts), id })
    const b = { flags: [], krav: [k('K1', 'fraga', ['1.1']), k('K2', 'fraga'), k('K3', 'kalkyl', ['1.1']), k('K4', 'info')] }
    expect(sels(b)).toEqual({ fragor: ['k:K1'], forbehall: [] })
    expect(anbudLists(b).fragor[0]).toEqual({ sel: 'k:K1', label: 'Leveranskrav', glyph: 'half', title: 't', refs: [], n: 1 })
  })
})

describe('headline numbers', () => {
  const posts = [
    post({ nr: '1', q: 10, t: 1, lvl: 'B', refs: [ref] }),
    post({ nr: '2', q: 30, t: 1, lvl: 'A' }),
    post({ nr: '3', q: null, t: 1, lvl: 'SM' }),
    post({ nr: '4', q: null, t: 1, lvl: 'A' }),
    post({ nr: '5', q: null, t: 1, lvl: 'SM', outside: true }),
    post({ nr: '6', q: null, t: 1, lvl: 'EXT' }),
  ]
  const bb = bundle(posts)
  const calc = calcOf(bb)
  test('the total leaves out the posts of unknown quantity, not options or EXT', () => {
    expect(calc.total).toBe(40)
    expect(unknownPosts(bb, calc)).toEqual(['3', '4'])
  })
  test('an estimator quantity makes it known', () => {
    expect(unknownPosts(bb, calcOf(bb, { '3': 2, '4': 1 }))).toEqual([])
  })
  test('the posts whose hours rest on assumed quantities', () => {
    expect(assumedPosts(bb, calc)).toEqual(['2'])
    const sm = bundle([post({ nr: '1', q: null, lvl: 'SM' })])
    expect(assumedPosts(sm, calcOf(sm))).toEqual([])
  })
  test('a result with only stated or counted quantities says nothing of assumed ones', () => {
    const stated = bundle([post({ nr: '1', q: 10, lvl: 'B', refs: [ref] }), post({ nr: '2', q: 5, lvl: 'R', refs: [ref] })])
    expect(assumedPosts(stated, calcOf(stated))).toEqual([])
  })
  test('an assumed post of no hours, an option or one the estimator set does not count', () => {
    const b2 = bundle([
      post({ nr: '1', q: 1000, lvl: 'B', refs: [ref] }),
      post({ nr: '2', q: 2, lvl: 'A' }),
      post({ nr: '3', q: 0, lvl: 'A' }),
      post({ nr: '4', q: 50, lvl: 'A', outside: true }),
      post({ nr: '5', q: 40, lvl: 'A' }),
    ])
    expect(assumedPosts(b2, calcOf(b2, { '5': 40 }))).toEqual(['2'])
  })
  test('Översikt names the posts the total leaves out in the prototype\'s words', () => {
    expect(unknownText(1)).toBe('1 post saknar mängd')
    expect(unknownText(2)).toBe('2 poster saknar mängd')
  })
})

describe('a moment with only unknown quantities', () => {
  const posts = [post({ nr: '1.1', q: null, lvl: 'SM' }), post({ nr: '1.2', q: null, lvl: 'SM', outside: true })]
  test('shows no hours', () => {
    const b = bundle(posts)
    expect(sectionUnknown(b.posts, calcOf(b))).toBe(true)
  })
  test('one known post gives the moment hours', () => {
    const b = bundle([...posts, post({ nr: '1.3', q: 2 })])
    expect(sectionUnknown(b.posts, calcOf(b))).toBe(false)
  })
  test('a moment of posts outside the hours has 0 h, and one estim could not count shows no hours', () => {
    const shown = ['st', ''].map((unit) => { const b = bundle([post({ nr: '1.1', q: null, lvl: 'EXT', unit })]); return sectionUnknown(b.posts, calcOf(b)) })
    expect(shown).toEqual([false, true])
  })
})

describe('words that would claim too much', () => {
  test('a result counts what Komplettera lists: the quantities read without one and the krav without a post (D51 b)', () => {
    const krv = [krav('kalkyl'), krav('kalkyl'), krav('fraga', ['1']), krav('kalkyl', ['1'])]
    expect(nextStep({ krav: krv, posts: [post({ nr: '1', q: 2 })] })).toEqual({ open: true, text: '2 att komplettera' })
    const missing = [post({ nr: '2', q: null }), post({ nr: '3', lvl: 'SM', q: 4 }), post({ nr: '4', q: 0 }), post({ nr: '5', unit: 'St', q: 1.5 })]
    const counts = [post({ nr: '6', q: null, outside: true }), post({ nr: '7', q: null, lvl: 'EXT' }), post({ nr: '8', q: null, unit: '%' }), post({ nr: '9', unit: 'm', q: 1.5 })]
    expect(nextStep({ krav: krv, posts: [...missing, ...counts] })).toEqual({ open: true, text: '6 att komplettera' })
  })
  test('a result with nothing left to complete reads Komplett, redo att skicka with a green dot (D18 a)', () => {
    const done = nextStep({ krav: [krav('fraga', ['1']), krav('kalkyl', ['1'])], posts: [post({ nr: '1', q: 2 })] })
    expect(resultStep(done, true)).toEqual({ text: 'Komplett, redo att skicka', color: '#5E8A70' })
    const lost = post({ nr: '2', q: null, lvl: 'EXT', unit: '' })
    const partial = (posts: Post[]) => nextStep({ krav: [], posts }).text
    expect(partial([post({ nr: '1', q: 2 }), lost])).toBe('1 post utanför kalkylen')
    expect(partial([post({ nr: '1', q: 2 }), lost, post({ nr: '3', q: 2, outside: true })])).toBe('2 poster utanför kalkylen')
    expect([partial([lost]), partial([])]).toEqual(['Läsningen stannade', 'Läsningen stannade'])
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
