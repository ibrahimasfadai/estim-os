// bun test injects describe/test/expect as globals; declared here so the app tsconfig (no bun types) stays clean.
declare const test: (name: string, fn: () => void) => void
declare const expect: (v: unknown) => { toBe(x: unknown): void; toEqual(x: unknown): void }
import type { Doc, Post, Ref } from '../types/bundle'
import { drawingCount, type LabelIndex } from './marks'

const at = (n: number) => Array.from({ length: n }, (_, i) => [10 + i, 20] as [number, number])
const INDEX: LabelIndex = { D2: { '1': { A1: at(4), A2: at(2) }, '2': { A1: at(3) }, '3': {} } }
const page = (duplicateOf?: { d: string; p: number }) => ({ status: 'read' as const, summary: '', ...(duplicateOf ? { duplicateOf } : {}) })
const DOCS = [
  { id: 'D1', pages: [page()] },
  { id: 'D2', pages: [page(), page(), page()] },
  { id: 'D3', pages: [page({ d: 'D2', p: 1 })] },  // a copy of D2 page 1
] as Doc[]
const post = (...qtyRefs: Ref[]): Post => ({ nr: '1.1', sec: '1', name: 'Armatur', q: 7, unit: 'st', t: 1, lvl: 'R', refs: [], qtyRefs })
const count = (...refs: Ref[]) => {
  const c = drawingCount(post(...refs), INDEX, DOCS)
  return c && { code: c.code, sheets: c.sheets.map((s) => [s.d, s.p, s.labels.map((l) => `${l.label} ${l.at.length}`).join(', '), s.bare]) }
}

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
