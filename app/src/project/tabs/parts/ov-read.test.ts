// @ts-ignore bun:test types are not installed for the app tsconfig
import { expect, test } from 'bun:test'
import type { Doc, Krav, Manifest, PageStatus, ProjectBundle } from '../../../types/bundle'
import type { FileCheck } from '../../../app/reading'
import { KR_ST } from './kr-status'
import { KRAV_L, kravRows, pageRows } from './ov-read'

// A row that no post has to take is most often a contract term, and those can cost money.
test('Leveranskrav says such a row has no post of its own, not that it costs nothing', () => {
  expect(KR_ST.info).toBe('Ingen egen post')
})

test('Översikt counts every requirement once, in the prototype\'s rows', () => {
  const k = (status: Krav['status'], cat: string, posts?: string[]) => ({ status, cat, posts })
  const krav = [
    k('kalkyl', 'arbete', ['1.1']), k('fraga', 'material', ['1.2']), // linked to a post, one of them asked
    k('info', 'villkor'), k('ej', 'arbete'), k('kalkyl', 'villkor'), // no post has to take them
    k('fraga', 'arbete', []), k('fraga', 'material'), k('kalkyl', 'arbete'), // work or material without a post
  ]
  const rows = kravRows(krav, true)
  expect(rows.map(([r, n]) => [KRAV_L[r], n])).toEqual([
    ['kopplade till post, fråga eller risk', 2],
    ['utförandekrav utan egen kostnad', 3],
    ['utan post, kan påverka priset', 3],
  ])
  expect(rows.reduce((a, [, n]) => a + n, 0)).toBe(krav.length)
})

const doc = (id: string, group: string, statuses: PageStatus[]): Doc => ({ id, name: id, short: id, group, type: '', file: `${id}.pdf`, kind: 'pdf', view: 'page', relevant: true, pages: statuses.map((status) => ({ status, summary: '' })) })
const bundle = (o: Partial<ProjectBundle>): ProjectBundle => ({
  meta: { id: 'x', name: 'T', client: 'K', kind: '', deadline: '', contract: '', role: '', status: '', kpi: { label: 'st', count: 1 }, addedAt: '' },
  files: [], docs: [], sections: [], posts: [], settings: [], crew: { mont: 1, hoursPerWeek: 40 },
  flags: [], krav: [], checklist: [], tables: [], products: [], overview: { scopeIn: [], scopeOut: [], lead: '' },
  reading: { rows: [], steps: [], summary: [] }, fill: [], anbud: { title: 'Anbud', docTitle: '', recipient: '', sections: [], exports: [] },
  copy: {}, search: { suggest: [] }, ...o,
})
const check = (name: string, kind: FileCheck['kind'], pages: number): FileCheck => ({ name, bytes: 1, kind, pages })
const read = (ocr: Record<string, number[]> = {}): Manifest => ({ id: 'x', docs: Object.fromEntries(Object.entries(ocr).map(([d, o]) => [d, { pages: o.length, ar: [], lines: true, ocr: o }])) })

// Kv Sländan: the blank back of a scanned sheet, and a page of text read from its picture followed by its blank back.
// Underlag calls all three scanned, so Översikt does too. A page without text that was not read from its picture is
// counted by its document, as Underlag counts it.
test('a page read from its picture counts with the scanned pages, whatever it gave, as Underlag counts it', () => {
  const b = bundle({
    docs: [doc('D1', 'Övriga', ['none']), doc('D2', 'Övriga', ['read', 'none']), doc('D3', 'Övriga', ['none'])],
    files: [{ name: 'Baksida.pdf', pages: 1, doc: 'D1' }, { name: 'Beskrivning.pdf', pages: 2, doc: 'D2' }, { name: 'Plan.pdf', pages: 1, doc: 'D3' }],
  })
  expect(pageRows(b, read({ D1: [1], D2: [1, 2] }), null)).toEqual({ total: 4, post: 0, krav: 0, el: 0, other: 1, image: 3 })
})

test('a blank page of an el document is one to check, as Underlag says', () => {
  const b = bundle({ docs: [doc('D1', 'EL', ['read', 'none'])], files: [{ name: 'Beskrivning.pdf', pages: 2, doc: 'D1' }] })
  expect(pageRows(b, read(), null)).toEqual({ total: 2, post: 0, krav: 0, el: 2, other: 0, image: 0 })
})

test('a page with the same text as an earlier page counts there, as Underlag counts it', () => {
  const d = doc('D1', 'EL', ['read', 'read'])
  d.pages[1].duplicateOf = { d: 'D1', p: 1 }
  const b = bundle({ docs: [d], files: [{ name: 'Beskrivning.pdf', pages: 2, doc: 'D1' }] })
  expect(pageRows(b, read(), null)).toEqual({ total: 1, post: 0, krav: 0, el: 1, other: 0, image: 0 })
})

test('a copy of a file counts its pages once, through the original, and a file no document opens still counts', () => {
  const b = bundle({
    docs: [doc('D1', 'EL', ['read', 'read'])],
    files: [{ name: 'Beskrivning.pdf', pages: 2, doc: 'D1' }, { name: 'Beskrivning.pdf', folder: 'äldre', pages: 2 }, { name: 'Mängder.xlsx', pages: 1 }],
  })
  const files = [check('Beskrivning.pdf', 'pdf', 2), check('äldre/Beskrivning.pdf', 'duplicate', 0), check('Mängder.xlsx', 'xlsx', 1)]
  expect(pageRows(b, read(), files).total).toBe(3)
  expect(pageRows(b, read(), files).other).toBe(1)
})
