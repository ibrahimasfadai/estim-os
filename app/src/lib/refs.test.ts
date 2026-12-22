// bun test injects describe/test/expect as globals; declared here so the app tsconfig (no bun types) stays clean.
declare const test: (name: string, fn: () => void) => void
declare const expect: (v: unknown) => { toBe(x: unknown): void; toEqual(x: unknown): void }
import type { LinesFile, Ref } from '../types/bundle'
import { chipNames, quoted, refKey, refLabel, resolveQuote } from './refs'

const short = (d: string) => ({ D1: 'Beskr.', D2: 'Plan' })[d] ?? d
const pages = (d: string) => (d === 'D2' ? 1 : 12)
const name = (r: Ref) => refLabel(r, short, pages)
const names = (refs: Ref[]) => { const m = chipNames(refs, name); return refs.map((r) => m.get(refKey(r))) }

test('two different sources of one line never get the same chip name', () => {
  // the shapes of the real results: several quotes on one page, one model label on several pages, a drawing
  const refs: Ref[] = [
    { d: 'D1', p: 5, q: 'Laddboxar monteras på vägg' },
    { d: 'D1', p: 5, q: 'Kabel dras i befintligt rör' },
    { d: 'D1', p: 3, q: 'Lastbalansering ska ingå' },
    { d: 'D1', p: 5, q: 'Laddplatserna skyltas' },
    { d: 'D1', p: 4, q: 'Belysningen ses över', label: 'D1 s. 1' },
    { d: 'D1', p: 6, q: 'Jordfelsbrytare typ B', label: 'D1 s. 1' },
    { d: 'D2', p: 1, q: 'LB1' },
    { d: 'D2', p: 1, sym: { codes: ['LB1'] } },
    { d: 'D2', p: 1, q: 'LB1', rows: ['r1'] },
  ]
  const got = names(refs)
  expect(new Set(got).size).toBe(refs.length)
  expect(got.slice(0, 4)).toEqual(['Beskr. s. 5 · 1', 'Beskr. s. 5 · 2', 'Beskr. s. 3', 'Beskr. s. 5 · 3'])
  expect(got[4]).toBe('D1 s. 1 · 1')
})

test('a name nothing else has stays as it is', () => {
  expect(names([{ d: 'D1', p: 4, q: 'a' }, { d: 'D1', p: 5, q: 'b' }, { d: 'D2', p: 1, q: 'c' }])).toEqual(['Beskr. s. 4', 'Beskr. s. 5', 'Plan'])
})

test('one source listed twice is one source, with one name', () => {
  const r: Ref = { d: 'D1', p: 5, q: 'Laddplatserna skyltas' }
  expect(names([r, { d: 'D1', p: 5, q: 'annat' }, { ...r }])).toEqual(['Beskr. s. 5 · 1', 'Beskr. s. 5 · 2', 'Beskr. s. 5 · 1'])
})

test('a text is quoted when a quote of the refs prints it, as resolveQuote matches', () => {
  const refs: Ref[] = [{ d: 'D1', p: 1, q: 'Laddboxhållare Polebox 270 S' }, { d: 'D1', p: 1, sym: { codes: ['L1'] } }]
  expect(quoted('Polebox 270 S', refs)).toBe(true)
  expect(quoted('POLEBOX  270 s', refs)).toBe(true)
  expect(quoted('POLEBOX-270S', refs)).toBe(false)
  expect(quoted('L1', refs)).toBe(false)
  expect(quoted('', refs)).toBe(false)
})

test('a code the reading shortened from a word of the quote is not quoted', () => {
  const refs: Ref[] = [{ d: 'D1', p: 1, q: 'Brandtätning av genomföringar' }, { d: 'D2', p: 1, q: 'Glamox D70-S195 G2' }]
  expect(quoted('BRANDTÄTN', refs)).toBe(false)
  expect(quoted('Brandtätning', refs)).toBe(true)
  expect(quoted('D70-S195', refs)).toBe(true)
  expect(quoted('D70', refs)).toBe(true)
  expect(quoted('S19', refs)).toBe(false)
})

test('a word broken over two lines, quoted joined as the check step keeps it, is boxed on both lines', () => {
  const lines: LinesFile = [[[10, 34, 60, 2, 'Kabelstegen monteras under bjälk'], [10, 37, 55, 2, 'laget i hela korridoren.']]]
  expect(resolveQuote(lines, 1, 'monteras under bjälklaget i hela')?.map((r) => r[1])).toEqual([34, 37])
  expect(resolveQuote(lines, 1, 'bjälklaget')?.map((r) => r[1])).toEqual([34, 37])
  expect(resolveQuote(lines, 1, 'monteras under bjälksaget i hela')).toBe(null)
})
