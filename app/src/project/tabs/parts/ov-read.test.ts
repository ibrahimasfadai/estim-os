// @ts-ignore bun:test types are not installed for the app tsconfig
import { expect, test } from 'bun:test'
import type { Doc, Krav, PageStatus, ProjectBundle } from '../../../types/bundle'
import type { FileCheck } from '../../../app/reading'
import { KRAV_ST } from '../../Kallpanel/ContextCard'
import { KR_ST } from './kr-status'
import { KRAV_L, kravRows, pageRows } from './ov-read'

// A row that no post has to take is most often a contract term, and those can cost money.
test('the source card names a row judged by itself as Leveranskrav does', () => {
  expect(KRAV_ST.info).toBe(KR_ST.info)
})

test('Leveranskrav says such a row is judged by itself, not that it costs nothing', () => {
  expect(KR_ST.info).toBe('Bedöms för sig')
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

// Kv Sländan: the blank back of a scanned sheet, and a page of text read from its picture followed by its blank back.
test('a blank page that no el document holds counts with the scanned pages, not as a page that does not concern el', () => {
  const b = bundle({
    docs: [doc('D1', 'Övriga', ['none']), doc('D2', 'Övriga', ['read', 'none'])],
    files: [{ name: 'Baksida.pdf', pages: 1, doc: 'D1' }, { name: 'Beskrivning.pdf', pages: 2, doc: 'D2' }],
  })
  expect(pageRows(b, null)).toEqual({ total: 3, post: 0, krav: 0, el: 0, other: 1, image: 2 })
})

test('a blank page of an el document is one to check, as Underlag says', () => {
  const b = bundle({ docs: [doc('D1', 'EL', ['read', 'none'])], files: [{ name: 'Beskrivning.pdf', pages: 2, doc: 'D1' }] })
  expect(pageRows(b, null)).toEqual({ total: 2, post: 0, krav: 0, el: 2, other: 0, image: 0 })
})

test('a copy of a file counts its pages once, through the original, and a file no document opens still counts', () => {
  const b = bundle({
    docs: [doc('D1', 'EL', ['read', 'read'])],
    files: [{ name: 'Beskrivning.pdf', pages: 2, doc: 'D1' }, { name: 'Beskrivning.pdf', folder: 'äldre', pages: 2 }, { name: 'Mängder.xlsx', pages: 1 }],
  })
  const files = [check('Beskrivning.pdf', 'pdf', 2), check('äldre/Beskrivning.pdf', 'duplicate', 0), check('Mängder.xlsx', 'xlsx', 1)]
  expect(pageRows(b, files).total).toBe(3)
  expect(pageRows(b, files).other).toBe(1)
})
