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

test('a word broken over two lines, quoted joined as the check step keeps it, is boxed on both lines', () => {
  const lines: LinesFile = [[[10, 34, 60, 2, 'Kabelstegen monteras under bjälk'], [10, 37, 55, 2, 'laget i hela korridoren.']]]
  expect(resolveQuote(lines, 1, 'monteras under bjälklaget i hela')?.map((r) => r[1])).toEqual([34, 37])
  expect(resolveQuote(lines, 1, 'bjälklaget')?.map((r) => r[1])).toEqual([34, 37])
  expect(resolveQuote(lines, 1, 'monteras under bjälksaget i hela')).toBe(null)
})

test('identical text on different lines has separate chips and opens at the chosen occurrence', () => {
  const lines: LinesFile = [[[2, 5, 6, 2, 'L1'], [2, 7, 6, 2, 'L2'], [2, 9, 6, 2, 'L1']]]
  const refs = [1, 3].map((line) => ({ d: 'D1', p: 1, line, endLine: line, q: 'L1' }))
  expect(names([...refs, { ...refs[1] }])).toEqual(['Beskr. s. 1 · 1', 'Beskr. s. 1 · 2', 'Beskr. s. 1 · 2'])
  expect(refs.map((r) => resolveQuote(lines, r.p, r.q, r.line, r.endLine))).toEqual([[[2, 5, 6, 2]], [[2, 9, 6, 2]]])
  expect(resolveQuote(lines, 1, 'L1')).toEqual([[2, 5, 6, 2]])
  expect(resolveQuote(lines, 1, 'L1', 2, 2)).toBe(null)
  expect(resolveQuote(lines, 1, 'L1', 1, 3)).toBe(null)
})

test('a range must match both ends of a unique quote, without guessing at digits or bounds', () => {
  const lines: LinesFile = [[[1, 1, 6, 1, 'L2 L2'], [1, 2, 7, 1, '12-'], [1, 3, 7, 1, '14 st'], [1, 4, 7, 1, '5,6 m']]]
  expect(resolveQuote(lines, 1, '12–14 st', 2, 3)?.map((r) => r[1])).toEqual([2, 3])
  expect(resolveQuote(lines, 1, '1214 st', 2, 3)).toBe(null)
  expect(resolveQuote(lines, 1, '12–15 st', 2, 3)).toBe(null)
  expect(resolveQuote(lines, 1, '4 st', 3, 3)).toBe(null)
  expect(resolveQuote(lines, 1, '6 m', 4, 4)).toBe(null)
  expect(resolveQuote(lines, 1, 'L2', 1, 1)).toBe(null)
  expect(resolveQuote(lines, 1, 'L2 L2', 1, 1)).toEqual([[1, 1, 6, 1]])
  for (const [a, b] of [[0, 3], [3, 5], [3, 2], [3], [undefined, 3], [3, 3.1], [1, 3]]) {
    expect(resolveQuote(lines, 1, '14 st', a, b)).toBe(null)
  }
})

test('numbered quotes keep all numeric punctuation and legacy excerpts still resolve', () => {
  for (const [value, tail] of [['12.345,67', '67'], ['12,345.67', '67'], ['1.234.567', '567']]) {
    const boxes: LinesFile = [[[0, 0, 99, 2, value + ' m']]]
    expect(resolveQuote(boxes, 1, tail + ' m', 1, 1)).toBe(null)
    expect(resolveQuote(boxes, 1, tail + ' m')?.length).toBe(1)
    expect(resolveQuote(boxes, 1, value + ' m', 1, 1)).toEqual([[0, 0, 99, 2]])
  }
  const split: LinesFile = [[[0, 0, 5, 2, '14'], [5, 0, 2, 2, ','], [7, 0, 7, 2, '50 m']]]
  for (const quote of ['14,50 m', '14\n,\n50 m']) {
    expect(resolveQuote(split, 1, quote, 1, 3)).toEqual([[0, 0, 5, 2], [5, 0, 2, 2], [7, 0, 7, 2]])
  }
  expect(resolveQuote(split, 1, '50 m', 3, 3)).toEqual([[7, 0, 7, 2]])
  for (const [a, b] of [['14,', '50 m'], ['14', ',50 m'], ['𝟙4,', '5𝟘 m']]) {
    const pair: LinesFile = [[[0, 0, 7, 2, a], [7, 0, 7, 2, b]]]
    expect(resolveQuote(pair, 1, a + b, 1, 2)).toEqual([[0, 0, 7, 2], [7, 0, 7, 2]])
  }
})
