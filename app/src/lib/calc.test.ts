// bun test injects describe/test/expect as globals; declared here so the app tsconfig (no bun types) stays clean.
declare const describe: (name: string, fn: () => void) => void
declare const test: (name: string, fn: () => void) => void
declare const expect: (v: unknown) => { toBe(x: unknown): void; toEqual(x: unknown): void; toBeNull(): void; toBeLessThan(x: number): void }
import { computeCalc, evalExpr, weeksFor } from './calc'
import { emptyProj, type ProjState } from '../state/store'
import type { Post, ProjectBundle } from '../types/bundle'

const post = (o: Partial<Post> & Pick<Post, 'nr' | 'sec'>): Post => ({ name: o.nr, q: 1, unit: 'st', t: 1, lvl: 'A', refs: [], ...o })

function bundle(posts: Post[], extra: Partial<ProjectBundle> = {}): ProjectBundle {
  return {
    meta: { id: 'kolven', name: 'T', client: 'K', kind: 'x', deadline: '2026-12-21', contract: '', role: '', status: '', kpi: { label: 'lägenheter', count: 82 }, addedAt: '2026-12-07T09:00:00' },
    files: [], docs: [],
    sections: [...new Set(posts.map((p) => p.sec))].map((k) => ({ k, name: k === '1' ? 'Projektering och handlingar' : 'Moment ' + k })),
    posts,
    settings: [{ id: 'bem', label: 'Bemanning', items: [{ id: 'mont', label: 'Montörer', value: 4 }, { id: 'bank', label: 'Bänkuttag per kök', value: 3 }] }],
    crew: { mont: 4, hoursPerWeek: 40 },
    flags: [], krav: [], checklist: [], tables: [], products: [],
    overview: { scopeIn: [], scopeOut: [], lead: '' },
    reading: { rows: [], steps: [], summary: [] }, fill: [],
    anbud: { title: 'Anbud', docTitle: 'Anbud', recipient: '', sections: [], exports: [] },
    copy: {}, search: { suggest: [] },
    ...extra,
  }
}
const st = (o: Partial<ProjState> = {}): ProjState => ({ ...emptyProj(), ...o })
const close = (a: number, b: number) => expect(Math.abs(a - b)).toBeLessThan(1e-6)

describe('evalExpr', () => {
  const env: Record<string, number> = { lgh: 82, kok: 83, bank: 3 }
  const look = (k: string) => env[k]
  test('arithmetic and precedence', () => {
    expect(evalExpr('1 + 2 * 3', look)).toBe(7)
    expect(evalExpr('(1 + 2) * 3', look)).toBe(9)
    expect(evalExpr('10 / 4 - 1', look)).toBe(1.5)
    expect(evalExpr('-2 + 5', look)).toBe(3)
    expect(evalExpr('0,5 * 4', look)).toBe(2)
    expect(evalExpr('3 × 4 ÷ 2', look)).toBe(6)
  })
  test('identifiers and functions', () => {
    expect(evalExpr('kok*bank', look)).toBe(249)
    expect(evalExpr('round(53/2.5)', look)).toBe(21)
    expect(evalExpr('round(10/3, 1)', look)).toBe(3.3)
    expect(evalExpr('max(lgh, kok) - min(1, 2)', look)).toBe(82)
    expect(evalExpr('ceil(lgh/25)', look)).toBe(4)
  })
  test('errors return null', () => {
    expect(evalExpr('okänd*2', look)).toBeNull()
    expect(evalExpr('2 +', look)).toBeNull()
    expect(evalExpr('(2', look)).toBeNull()
    expect(evalExpr('', look)).toBeNull()
    expect(evalExpr('2 $ 3', look)).toBeNull()
  })
})

describe('computeCalc', () => {
  test('q × t, sections and segments', () => {
    const b = bundle([post({ nr: '6.1', sec: '6', q: 825, t: 0.55, lvl: 'R' }), post({ nr: '6.2', sec: '6', q: 71, t: 0.5, lvl: 'B' }), post({ nr: '7.1', sec: '7', q: 10, t: 2, lvl: 'A' })])
    const c = computeCalc(b, st())
    close(c.posts['6.1'].h, 453.75)
    close(c.sections[0].h, 453.75 + 35.5)
    close(c.total, 453.75 + 35.5 + 20)
    close(c.seg.R, 453.75); close(c.seg.B, 35.5); close(c.seg.A, 20)
    close(c.stated, 453.75 + 35.5)
  })

  test('% posts chain in bundle order (tillägg, then arbetsledning on top)', () => {
    const b = bundle([
      post({ nr: '4.1', sec: '4', q: 100, t: 1 }),
      post({ nr: '5.1', sec: '5', q: 200, t: 1 }),
      post({ nr: '12.1', sec: '12', q: null, unit: '%', t: 0.1, pctOf: { secs: ['4', '5'], label: 'moment 4–5' } }),
      post({ nr: '12.2', sec: '12', q: null, unit: '%', t: 0.08, pctOf: { secs: ['5'], label: 'moment 5' } }),
      post({ nr: '12.4', sec: '12', q: null, unit: '%', t: 0.1, pctOf: { secs: ['4', '5'], posts: ['12.1', '12.2'], label: 'arbetsledning' } }),
    ])
    const c = computeCalc(b, st())
    close(c.posts['12.1'].h, 30)
    close(c.posts['12.2'].h, 16)
    close(c.posts['12.4'].base!, 300 + 30 + 16)
    close(c.posts['12.4'].h, 34.6)
    close(c.total, 300 + 30 + 16 + 34.6)
    expect(c.posts['12.1'].qSrc).toBe('pct')
  })

  test('% rate override updates the chain live and marks the post Satt av dig', () => {
    const b = bundle([
      post({ nr: '4.1', sec: '4', q: 1000, t: 1 }),
      post({ nr: '12.1', sec: '12', q: null, unit: '%', t: 0.1, editableRate: true, pctOf: { secs: ['4'], label: '' } }),
      post({ nr: '12.4', sec: '12', q: null, unit: '%', t: 0.1, pctOf: { secs: ['4'], posts: ['12.1'], label: '' } }),
    ])
    const c = computeCalc(b, st({ overrides: { '12.1': { t: 0.15 } } }))
    close(c.posts['12.1'].h, 150)
    close(c.posts['12.4'].h, 115)
    expect(c.posts['12.1'].lvl).toBe('I')
    expect(c.posts['12.1'].tOverridden).toBe(true)
    close(c.total, 1265)
  })

  test('negative rate works as a deduction (seriefaktor)', () => {
    const b = bundle([post({ nr: '2.1', sec: '2', q: 100, t: 10 }), post({ nr: '2.9', sec: '2', q: null, unit: '%', t: -0.08, pctOf: { posts: ['2.1'], label: 'typrum' } })])
    close(computeCalc(b, st()).total, 920)
  })

  test('overrides: quantity and time, level transitions', () => {
    const b = bundle([
      post({ nr: '1', sec: '1', q: 10, t: 2, lvl: 'A' }),
      post({ nr: '2', sec: '2', q: null, t: 3, lvl: 'SM' }),
      post({ nr: '3', sec: '2', q: 5, t: 1, lvl: 'B' }),
    ])
    const c0 = computeCalc(b, st())
    expect(c0.posts['2'].inTotal).toBe(false)
    expect(c0.missing).toEqual(['2'])
    close(c0.total, 25)
    const c = computeCalc(b, st({ overrides: { '1': { q: 12 }, '2': { q: 4 }, '3': { t: 1.5 } } }))
    expect(c.posts['1'].lvl).toBe('I')
    expect(c.posts['2'].lvl).toBe('SC')
    expect(c.posts['3'].lvl).toBe('B')
    expect(c.posts['3'].overridden).toBe(true)
    expect(c.posts['2'].inTotal).toBe(true)
    close(c.total, 24 + 12 + 7.5)
    close(c.seg.I, 24 + 12)
    close(c.seg.B, 7.5)
    expect(c.missing).toEqual([])
  })

  test('SM with an estimate stays outside the total until its quantity is set', () => {
    const b = bundle([post({ nr: '1', sec: '1', q: null, t: 2, lvl: 'SM', estimate: { q: 10, lo: 8, hi: 14, basis: 'x' } })])
    const c = computeCalc(b, st())
    expect(c.posts['1'].q).toBe(10)
    expect(c.posts['1'].inTotal).toBe(false)
    close(c.posts['1'].hRaw, 20)
    close(c.total, 0)
    const timeOnly = computeCalc(b, st({ overrides: { '1': { t: 3 } } })).posts['1']
    expect(timeOnly.lvl).toBe('SM')
    expect(timeOnly.inTotal).toBe(false)
  })

  test('qFrom takes the quantity from symbol boxes; override still wins', () => {
    const b = bundle([post({ nr: '6.1', sec: '6', q: 800, t: 0.55, lvl: 'R', qFrom: { doc: 'e1', codes: ['L1i'] } }), post({ nr: '6.3', sec: '6', q: 1, t: 0.2, lvl: 'R', qFrom: { doc: 'e1', codes: ['L3k', 'L4k'] } })])
    const sym = { e1: { L1i: 825, L3k: 290, L4k: 8 } }
    const c = computeCalc(b, st(), sym)
    expect(c.posts['6.1'].q).toBe(825)
    expect(c.posts['6.1'].qSrc).toBe('qFrom')
    expect(c.posts['6.3'].q).toBe(298)
    // without sym data the bundle quantity is used
    expect(computeCalc(b, st()).posts['6.1'].q).toBe(800)
    const o = computeCalc(b, st({ overrides: { '6.1': { q: 820 } } }), sym)
    expect(o.posts['6.1'].q).toBe(820)
    expect(o.posts['6.1'].qSrc).toBe('override')
  })

  test('accepted Förslag becomes Satt av dig', () => {
    const b = bundle([post({ nr: '9.2', sec: '9', q: 8, t: 4, lvl: 'SP', qFrom: { doc: 'e8', codes: ['VPS'] } })])
    expect(computeCalc(b, st()).posts['9.2'].lvl).toBe('SP')
    expect(computeCalc(b, st({ accepted: { '9.2': '2026-12-07T10:00:00Z' } })).posts['9.2'].lvl).toBe('I')
    expect(computeCalc(b, st({ accepted: { 'e8:VPS': '2026-12-07T10:00:00Z' } })).posts['9.2'].lvl).toBe('I')
  })

  test('outside and EXT posts never count in the total', () => {
    const b = bundle([
      post({ nr: '1', sec: '1', q: 10, t: 1 }),
      post({ nr: 'A', sec: '1', q: 160, t: 0.15, outside: true, option: 'A' }),
      post({ nr: 'X', sec: '1', q: 1, t: 0, lvl: 'EXT' }),
    ])
    const c = computeCalc(b, st())
    close(c.total, 10)
    close(c.outside, 24)
    expect(c.posts['A'].h).toBe(0)
    close(c.posts['A'].hRaw, 24)
    expect(c.options).toEqual(['A'])
    expect(c.posts['X'].inTotal).toBe(false)
    // a % post does not pick up outside posts
    const b2 = bundle([...b.posts, post({ nr: '9', sec: '9', q: null, unit: '%', t: 0.1, pctOf: { secs: ['1'], label: '' } })])
    close(computeCalc(b2, st()).posts['9'].h, 1)
  })

  test('formula over settings and counts, follows the setting live', () => {
    const b = bundle([post({ nr: '2.7', sec: '2', q: 200, t: 0.5, lvl: 'R', formula: { expr: 'kok*bank', label: 'kök × bänkuttag' } }), post({ nr: '2.8', sec: '2', q: 5, t: 1, formula: { expr: 'kpi*2', label: '' } })], {
      settings: [{ id: 'g', label: 'G', items: [{ id: 'kok', label: 'Kök', value: 83 }, { id: 'bank', label: 'Bänkuttag', value: 3 }] }],
    })
    const c = computeCalc(b, st())
    expect(c.posts['2.7'].q).toBe(249)
    expect(c.posts['2.7'].qSrc).toBe('formula')
    expect(c.posts['2.8'].q).toBe(164)
    const c2 = computeCalc(b, st({ settings: { bank: 4 } }))
    expect(c2.posts['2.7'].q).toBe(332)
    expect(c2.posts['2.7'].lvl).toBe('R')
    // a broken formula falls back to the bundle quantity
    const b3 = bundle([post({ nr: '1', sec: '1', q: 7, t: 1, formula: { expr: 'saknas*2', label: '' } })])
    expect(computeCalc(b3, st()).posts['1'].q).toBe(7)
  })

  test('weeks from crew on site hours, projektering left out', () => {
    const b = bundle([post({ nr: '1.1', sec: '1', q: 524, t: 1 }), post({ nr: '6.1', sec: '6', q: 3819, t: 1 })])
    const c = computeCalc(b, st())
    close(c.total, 4343)
    close(c.siteHours, 3819)
    expect(c.offsite).toEqual(['1'])
    expect(c.mont).toBe(4)
    expect(c.weeks).toBe(24)
    expect(computeCalc(b, st({ settings: { mont: 6 } })).weeks).toBe(16)
    expect(weeksFor(c, 2)).toBe(48)
  })
})
