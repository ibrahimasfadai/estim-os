// bun test injects describe/test/expect as globals; declared here so the app tsconfig (no bun types) stays clean.
declare const test: (name: string, fn: () => void) => void
declare const expect: (v: unknown) => { toBe(x: unknown): void; toEqual(x: unknown): void }
import type { Doc, Post, Ref } from '../types/bundle'
import { drawingCount, noCountWhy, type LabelIndex, type Overlaps } from './marks'

const at = (n: number) => Array.from({ length: n }, (_, i) => [10 + i, 20] as [number, number])
// D4 pages 1 and 2 are two parts of one floor: A1 at [90, 20] on page 1 is A1 at [10, 30] on page 2
const INDEX: LabelIndex = {
  D2: { '1': { A1: at(4), A2: at(2) }, '2': { A1: at(3) }, '3': {} },
  D4: { '1': { A1: [[50, 20], [90, 20]], A2: [[91, 20]] }, '2': { A1: [[10, 30], [60, 30]], A2: [[11, 30]] } },
}
const page = (duplicateOf?: { d: string; p: number }) => ({ status: 'read' as const, summary: '', ...(duplicateOf ? { duplicateOf } : {}) })
const DOCS = [
  { id: 'D1', pages: [page()] },
  { id: 'D2', pages: [page(), page(), page()] },
  { id: 'D3', pages: [page({ d: 'D2', p: 1 })] },  // a copy of D2 page 1
  { id: 'D4', pages: [page(), page()] },
] as Doc[]
const OVERLAPS: Overlaps = { D4: { '2': { d: 'D4', p: 1, at: { A1: [[10, 30]], A2: [[11, 30]] } } } }
const post = (...qtyRefs: Ref[]): Post => ({ nr: '1.1', sec: '1', name: 'Armatur', q: 7, unit: 'st', t: 1, lvl: 'R', refs: [], qtyRefs })
const count = (...refs: Ref[]) => {
  const c = drawingCount(post(...refs), INDEX, DOCS, OVERLAPS)
  return c && { code: c.code, sheets: c.sheets.map((s) => [s.d, s.p, s.labels.map((l) => `${l.label} ${l.at.length}`).join(', '), s.bare]) }
}
const shared = (...refs: Ref[]) => drawingCount(post(...refs), INDEX, DOCS, OVERLAPS)?.sheets.map((s) => s.shared ?? null)

test('a checked crop of a longer label never identifies other copies of the shorter label', () => {
  const ref = { d: 'D2', p: 1, line: 2, endLine: 2, q: 'A1' }
  const crop = { ...ref, partialLabel: true }
  expect(drawingCount(post(crop), INDEX, DOCS, OVERLAPS)?.code).toBe(null)
  expect(drawingCount(post(crop, { ...ref, line: 3, endLine: 3 }), INDEX, DOCS, OVERLAPS)?.code).toBe(4)
})

test('a line that quotes no drawing page has no drawing count', () => {
  expect(count({ d: 'D1', p: 1, q: 'A1' })).toBe(null)
})

test('a quote that is one label, also repeated, counts every place it is printed on each sheet', () => {
  expect(count({ d: 'D2', p: 1, q: 'A1' }, { d: 'D2', p: 1, q: 'A1  A1' }, { d: 'D2', p: 2, q: 'A1' })).toEqual({
    code: 7, sheets: [['D2', 1, 'A1 4', false], ['D2', 2, 'A1 3', false]],
  })
})

test('two labels on one sheet add up, and a copy counts as its original once', () => {
  expect(count({ d: 'D2', p: 1, q: 'A1' }, { d: 'D3', p: 1, q: 'A2' }, { d: 'D3', p: 1, q: 'A1' })).toEqual({
    code: 6, sheets: [['D2', 1, 'A1 4, A2 2', false]],
  })
})

test('code has no count on a sheet without labels, or where no quote is one label', () => {
  expect(count({ d: 'D2', p: 3, q: 'PLAN 3' })).toEqual({ code: null, sheets: [['D2', 3, '', true]] })
  expect(count({ d: 'D2', p: 1, q: 'A1' }, { d: 'D2', p: 2, q: 'A1 A2' })).toEqual({
    code: null, sheets: [['D2', 1, 'A1 4', false], ['D2', 2, '', false]],
  })
  expect(count({ d: 'D2', p: 2, q: 'toString' })).toEqual({ code: null, sheets: [['D2', 2, '', false]] })
})

test('a sheet read from the picture is why code has no count only when code found no label on it', () => {
  const [bare] = drawingCount(post({ d: 'D2', p: 3, q: 'PLAN 3' }), INDEX, DOCS, OVERLAPS)!.sheets
  const [labelled] = drawingCount(post({ d: 'D2', p: 2, q: 'A1 A2' }), INDEX, DOCS, OVERLAPS)!.sheets
  expect([noCountWhy(bare, true), noCountWhy(bare, false)]).toEqual(['bladets text är en bild', 'bladet har inga etiketter som text'])
  expect([noCountWhy(labelled, true), noCountWhy(labelled, false)]).toEqual(['citatet är inte en enda etikett', 'citatet är inte en enda etikett'])
})

test('a line of two labels, each quoted on another sheet, counts both on each sheet', () => {
  expect(count({ d: 'D2', p: 1, q: 'A2' }, { d: 'D2', p: 2, q: 'A1' })).toEqual({
    code: 9, sheets: [['D2', 1, 'A2 2, A1 4', false], ['D2', 2, 'A1 3', false]],
  })
})

test('a quote of several labels counts those of them that another quote of the line names alone', () => {
  expect(count({ d: 'D2', p: 2, q: 'A1' }, { d: 'D2', p: 1, q: 'A1 A2 A1' })).toEqual({
    code: 7, sheets: [['D2', 2, 'A1 3', false], ['D2', 1, 'A1 4', false]],
  })
  expect(count({ d: 'D2', p: 1, q: 'A1 A2' })).toEqual({ code: null, sheets: [['D2', 1, '', false]] })
  expect(count({ d: 'D2', p: 1, q: 'A1 A2 PLAN' }, { d: 'D2', p: 2, q: 'A1' })).toEqual({
    code: null, sheets: [['D2', 1, '', false], ['D2', 2, 'A1 3', false]],
  })
})

test('a place that two overlapping sheets both print counts once, on the earlier sheet, for a label named on both', () => {
  expect(count({ d: 'D4', p: 2, q: 'A1' }, { d: 'D4', p: 1, q: 'A1' })).toEqual({
    code: 3, sheets: [['D4', 2, 'A1 1', false], ['D4', 1, 'A1 2', false]],
  })
  expect(shared({ d: 'D4', p: 1, q: 'A1' }, { d: 'D4', p: 2, q: 'A1' })).toEqual([null, { d: 'D4', p: 1, n: 1 }])
  expect(count({ d: 'D4', p: 1, q: 'A1' }, { d: 'D4', p: 2, q: 'A1' }, { d: 'D4', p: 2, q: 'A2' })).toEqual({
    code: 4, sheets: [['D4', 1, 'A1 2, A2 1', false], ['D4', 2, 'A1 1, A2 0', false]],
  })
  expect(count({ d: 'D4', p: 2, q: 'A1' })).toEqual({ code: 2, sheets: [['D4', 2, 'A1 2', false]] })
  expect(shared({ d: 'D4', p: 2, q: 'A1' })).toEqual([null])
})

test('a shared place leaves out one place, also where two places of a label stand at one point', () => {
  const index: LabelIndex = { D4: { '1': { A1: [[90, 20]] }, '2': { A1: [[10, 30], [10, 30]] } } }
  expect(drawingCount(post({ d: 'D4', p: 1, q: 'A1' }, { d: 'D4', p: 2, q: 'A1' }), index, DOCS, OVERLAPS)?.code).toBe(2)
})
