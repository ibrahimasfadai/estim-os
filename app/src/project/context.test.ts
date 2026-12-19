declare const test: (name: string, fn: () => void) => void
declare const expect: (v: unknown) => { toEqual(x: unknown): void }
import type { ProjectBundle } from '../types/bundle'
import { refsOf } from './context'

test('a form field exposes the row, column and answer sources in order, even on the same page', () => {
  const source = (line: number) => ({ d: 'D1', p: 2, line, endLine: line, q: 'Pris' })
  const fields = [
    { id: 'A1', label: 'Rad', src: source(5), columnSrc: source(2), valueSrc: source(9), cell: '2!C7' },
    { id: 'A2', label: 'Rad', src: source(5), columnSrc: source(3), cell: '2!D7' },
    { id: 'A3', label: 'Rad', src: source(5), valueSrc: source(9) },
  ]
  const b = { anbud: { sections: [{ fields }] } } as ProjectBundle
  expect(refsOf(b, 'anbf:A1')).toEqual([source(5), source(2), source(9)])
  expect(refsOf(b, 'anbf:A2')).toEqual([source(5), source(3)])
  expect(refsOf(b, 'anbf:A3')).toEqual([source(5), source(9)])
})
