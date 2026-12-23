// bun test injects test/expect as globals; declared here so the app tsconfig (no bun types) stays clean.
declare const test: (name: string, fn: () => void) => void
declare const expect: (v: unknown) => { toBe(x: unknown): void; toEqual(x: unknown): void; toMatchObject(x: unknown): void }
import { reviewCalc, weeksFor } from './calc'
import { answered, invented } from '../project/invented'
import type { Post, ProjectBundle } from '../types/bundle'

const post = (o: Partial<Post> & Pick<Post, 'nr' | 'sec'>): Post => ({ name: o.nr, q: 1, unit: 'st', t: 1, lvl: 'A', refs: [], ...o })
const bundle = (posts: Post[], extra: Partial<ProjectBundle> = {}): ProjectBundle => ({
  ...invented, posts, sections: [...new Set(posts.map((p) => p.sec))].map((k) => ({ k, name: k === '1' ? 'Projektering och handlingar' : `Moment ${k}` })), ...extra,
})
const calc = (b: ProjectBundle, set?: Record<string, number>) => reviewCalc(b, answered(b, set))

test('a section and the bar add the hours the server gave each post, by where its quantity comes from', () => {
  const c = calc(bundle([post({ nr: '6.1', sec: '6', q: 820, t: 0.5, lvl: 'R' }), post({ nr: '6.2', sec: '6', q: 71, t: 0.5, lvl: 'B' }), post({ nr: '7.1', sec: '7', q: 10, t: 2 })]))
  expect(c.sections.map((s) => [s.k, s.h])).toEqual([['6', 445.5], ['7', 20]])
  expect(c.seg).toEqual({ B: 35.5, R: 410, A: 20, I: 0, S: 0 })
  expect(c.total).toBe(465.5)
})

test('a quantity the estimator corrected or filled in is theirs in the bar, and one still missing gives no hours', () => {
  const b = bundle([post({ nr: '2.1', sec: '2', q: 10, t: 2 }), post({ nr: '2.2', sec: '2', q: null, t: 3, lvl: 'SM' }), post({ nr: '2.3', sec: '2', q: 5, lvl: 'B' })])
  const before = calc(b)
  expect(before.posts['2.2']).toMatchObject({ lvl: 'SM', inTotal: false, h: 0 })
  expect(before.total).toBe(25)
  const after = calc(b, { '2.1': 12, '2.2': 4 })
  expect(['2.1', '2.2', '2.3'].map((nr) => [after.posts[nr].lvl, after.posts[nr].inTotal, after.posts[nr].overridden])).toEqual([['I', true, true], ['SC', true, true], ['B', true, false]])
  expect(after.seg).toEqual({ B: 5, R: 0, A: 0, I: 36, S: 0 })
})

test('an option, a post outside the calculation and one estim could not count are in no total', () => {
  const c = calc(bundle([post({ nr: '2.1', sec: '2', q: 10 }), post({ nr: 'A', sec: '2', q: 160, t: 0.15, outside: true }), post({ nr: 'X', sec: '2', lvl: 'EXT' }), post({ nr: 'U', sec: '2', q: null, unit: '', lvl: 'EXT' })]))
  expect([c.total, c.sections[0].h, c.outside, c.options]).toEqual([10, 10, 24, ['A', 'U']])
  expect(c.posts.A).toMatchObject({ h: 0, hRaw: 24, inTotal: false })
  expect(c.posts.X.inTotal).toBe(false)
})

test('the weeks are the crew\'s on the hours on site, projektering left out', () => {
  const b = bundle([post({ nr: '1.1', sec: '1', q: 524 }), post({ nr: '6.1', sec: '6', q: 3819 })])
  const c = calc(b)
  expect([c.total, c.siteHours, c.mont]).toEqual([4343, 3819, 4])
  expect([weeksFor(c, 4), weeksFor(c, 6), weeksFor(c, 2)]).toEqual([24, 16, 48])
  const item = (id: string, value: number) => ({ id, label: id, value })
  expect(calc({ ...b, settings: [{ id: 'bem', label: 'Bemanning', items: [item('mont', 6), item('hoursPerWeek', 36)] }] })).toMatchObject({ mont: 6, hoursPerWeek: 36 })
})
