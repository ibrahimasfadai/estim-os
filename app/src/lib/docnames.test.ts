// bun test injects describe/test/expect as globals; declared here so the app tsconfig (no bun types) stays clean.
declare const test: (name: string, fn: () => void) => void
declare const expect: (v: unknown) => { toBe(x: unknown): void; toEqual(x: unknown): void }
import type { Doc, Flag, Post, ProjectBundle } from '../types/bundle'
import { computeCalc } from './calc'
import { emptyProj } from '../state/store'
import { anbudLists } from './truth'
import { listText } from '../project/tabs/parts/an-lists'
import { anbudModel } from '../export/model'
import { nameDocs } from './docnames'
import { reviewed } from '../project/context'
import type { Review } from '../types/review'

const doc = (id: string, name: string): Doc => ({ id, name, short: id, group: 'EL', type: '', file: `${id}.pdf`, kind: 'pdf', view: 'page', relevant: true, pages: [{ status: 'read', summary: '' }] })
const DOCS = [doc('D1', 'Rambeskrivning el'), doc('D4', 'Administrativa föreskrifter'), doc('D16', 'Armaturlista')]
const flag = (title: string, desc = '', o: Partial<Flag> = {}): Flag => ({ id: 'f1', kind: 'saknas', title, desc, refs: [{ d: 'D4', p: 12, q: 'Anbud lämnas senast' }], posts: [], ...o })
const post = (o: Partial<Post>): Post => ({ nr: '1.1', sec: '1', name: 'Uttag', q: 4, unit: 'st', t: 0.5, lvl: 'A', refs: [{ d: 'D1', p: 3, q: 'Uttag i varje rum' }], ...o })

function bundle(o: Partial<ProjectBundle>): ProjectBundle {
  return {
    meta: { id: 'x', name: 'T', client: 'K', kind: '', deadline: '2026-12-20', contract: '', role: '', status: '', kpi: { label: 'st', count: 1 }, addedAt: '' },
    files: [], docs: DOCS, sections: [{ k: '1', name: 'Ett' }], posts: [], settings: [], crew: { mont: 1, hoursPerWeek: 40 },
    flags: [], krav: [], checklist: [], tables: [], products: [], overview: { scopeIn: [], scopeOut: [], lead: '' },
    reading: { rows: [], steps: [], summary: [] }, fill: [], anbud: { title: 'Anbud', docTitle: '', recipient: '', sections: [], exports: [] },
    copy: {}, search: { suggest: [] }, ...o,
  }
}
const titleOf = (text: string, tender = '') => nameDocs(bundle({ flags: [flag(text)] }), tender).flags[0].title

test('an id in the middle of a sentence becomes the name of its document', () => {
  expect(titleOf('Sista dag för frågor saknas i D4 och måste frågas')).toBe('Sista dag för frågor saknas i Administrativa föreskrifter och måste frågas')
})

test('an id with a page keeps its page', () => {
  expect(titleOf('Enligt D4 s. 12 ska anbudet vara giltigt')).toBe('Enligt Administrativa föreskrifter s. 12 ska anbudet vara giltigt')
})

test('two ids in one text both become names, and an id is a whole word', () => {
  expect(titleOf('D1 och D16 går isär, D4:s krav gäller')).toBe('Rambeskrivning el och Armaturlista går isär, Administrativa föreskrifter:s krav gäller')
  expect(titleOf('Typ AD1, D1a och D160')).toBe('Typ AD1, D1a och D160')
})

test('a token that is not a document of the result stays', () => {
  expect(titleOf('Dörr D9 i plan 2 enligt D1')).toBe('Dörr D9 i plan 2 enligt Rambeskrivning el')
})

test('a text that holds an id the tender prints as a word stays as it is, whole', () => {
  const tender = 'Dörrtyp D4 ska ha elslutbleck\nSe ritning'
  expect(titleOf('Elslutbleck för D4 saknas i D1', tender)).toBe('Elslutbleck för D4 saknas i D1')
  expect(titleOf('Elslutbleck saknas i D1', tender)).toBe('Elslutbleck saknas i Rambeskrivning el')
  expect(titleOf('Enligt D4 s. 12', 'Ritning D45 och AD4')).toBe('Enligt Administrativa föreskrifter s. 12')
})

test('a quote of the tender and its ref stay as they are', () => {
  const tender = '"Armatur D16 monteras i korridor"'
  const ref = { d: 'D16', p: 2, q: 'Armatur D16 monteras i korridor', label: 'D16 s. 2' }
  const b = nameDocs(bundle({ flags: [flag('Antal saknas', 'Beskrivningen säger "Armatur D16 monteras i korridor" men inte hur många', { refs: [ref] })] }), tender)
  expect(b.flags[0].desc).toBe('Beskrivningen säger "Armatur D16 monteras i korridor" men inte hur många')
  expect(b.flags[0].refs).toEqual([ref])
})

test('every shown text field gets the name, and refs, ids and numbers do not change', () => {
  const p = post({ name: 'Uttag enligt D1', basis: 'Antal från D1 s. 3', ingar: 'Allt i D1', note: 'Se D4', estimate: { q: 4, lo: 2, hi: 6, basis: 'D16 rad 4' } })
  const before = bundle({
    sections: [{ k: '1', name: 'D1 uttag', scope: 'Enligt D1' }], posts: [p], flags: [flag('D4 saknar datum', 'D4 s. 12')],
    krav: [{ id: 'k1', text: 'Enligt D1 ska', cat: 'arbete', status: 'fraga', refs: [{ d: 'D1', p: 1, q: 'ska' }], why: 'Se D4' }],
    checklist: [{ id: 'c1', label: 'D1 kanalisation', state: 'med', note: 'Se D1' }],
    tables: [{ id: 't1', title: 'Armaturer ur D16', note: 'D16 s. 1', cols: [{ k: 'typ', label: 'Typ i D16' }, { k: 'n', label: 'Antal', num: true }], rows: [{ id: 'r1', cells: { typ: 'Se D16', n: 7 }, refs: [{ d: 'D16', p: 1, q: 'A1' }] }] }],
    products: [{ id: 'p1', code: 'A1', name: 'Armatur ur D16', data: 'D16 rad 1', q: 7, unit: 'st', lvl: 'B', refs: [{ d: 'D16', p: 1, q: 'A1' }], posts: [] }],
    overview: { scopeIn: ['Uttag enligt D1'], scopeOut: ['Allt i D4'], lead: '' },
    docs: [{ ...DOCS[0], pages: [{ status: 'read', summary: 'Hänvisar till D4' }] }, DOCS[1], DOCS[2]],
  })
  const b = nameDocs(before, '')
  const n = { D1: 'Rambeskrivning el', D4: 'Administrativa föreskrifter', D16: 'Armaturlista' }
  expect([b.sections[0].name, b.sections[0].scope]).toEqual([`${n.D1} uttag`, `Enligt ${n.D1}`])
  expect([b.posts[0].name, b.posts[0].basis, b.posts[0].ingar, b.posts[0].note, b.posts[0].estimate]).toEqual([`Uttag enligt ${n.D1}`, `Antal från ${n.D1} s. 3`, `Allt i ${n.D1}`, `Se ${n.D4}`, { q: 4, lo: 2, hi: 6, basis: `${n.D16} rad 4` }])
  expect([b.flags[0].title, b.flags[0].desc, b.krav[0].text, b.krav[0].why]).toEqual([`${n.D4} saknar datum`, `${n.D4} s. 12`, `Enligt ${n.D1} ska`, `Se ${n.D4}`])
  expect([b.checklist[0].label, b.checklist[0].note]).toEqual([`${n.D1} kanalisation`, `Se ${n.D1}`])
  expect([b.tables[0].title, b.tables[0].note, b.tables[0].cols[0].label, b.tables[0].rows[0].cells]).toEqual([`Armaturer ur ${n.D16}`, `${n.D16} s. 1`, `Typ i ${n.D16}`, { typ: `Se ${n.D16}`, n: 7 }])
  expect([b.products[0].name, b.products[0].data, b.overview.scopeIn, b.overview.scopeOut, b.docs[0].pages[0].summary]).toEqual([`Armatur ur ${n.D16}`, `${n.D16} rad 1`, [`Uttag enligt ${n.D1}`], [`Allt i ${n.D4}`], `Hänvisar till ${n.D4}`])
  expect([b.docs.map((d) => [d.id, d.name]), b.posts[0].refs, b.krav[0].refs, b.tables[0].rows[0].refs, b.products[0].refs]).toEqual([before.docs.map((d) => [d.id, d.name]), p.refs, before.krav[0].refs, before.tables[0].rows[0].refs, before.products[0].refs])
  expect(computeCalc(b, emptyProj(), {}).total).toBe(computeCalc(before, emptyProj(), {}).total)
})

test('the copy of a list and the exported calculation file name the document', () => {
  const b = nameDocs(bundle({ flags: [flag('Giltighetstid saknas i D4', 'Enligt D4 s. 12 gäller inget datum')], posts: [post({ name: 'Uttag enligt D1', basis: 'Antal från D1 s. 3' })] }), '')
  const copied = listText('Frågor', anbudLists(b, true).fragor, (d) => b.docs.find((x) => x.id === d)?.name ?? d)
  expect(copied).toBe('Frågor\n\n1. Giltighetstid saknas i Administrativa föreskrifter\nEnligt Administrativa föreskrifter s. 12 gäller inget datum\nKälla: Administrativa föreskrifter s. 12')
  const row = anbudModel(b, computeCalc(b, emptyProj(), {}), emptyProj()).calcRows[0]
  expect([row.name, row.norm]).toEqual(['Uttag enligt Rambeskrivning el', 'Antal från Rambeskrivning el s. 3'])
})

test("a private reading names its documents against the codes its tender prints, in its own prose and in the server's purchases and checklist, whose figures stay the server's", () => {
  const before = bundle({
    posts: [post({ name: 'Elslutbleck dörr D4', basis: 'Uttag redovisade på planritning D1' })], flags: [flag('Brandlarm saknas i D1')],
    products: [{ id: 'p1', code: 'A1', name: 'Armatur', q: 3, unit: 'st', lvl: 'B', refs: [], posts: [] }],
    checklist: [{ id: 'c1', label: 'Kanalisation', state: 'saknas' }],
  })
  // the tender prints D4 as a door type and D16 as a luminaire type, though no quote holds either
  const review = (printed: string[] | null) => ({
    products: [{ id: 'p1', code: 'A1', name: 'Armatur ur D1', data: 'D16 rad 1', q: 7, unit: 'st', lvl: 'B', refs: [], posts: [] }],
    checklist: [{ id: 'c1', label: 'D1 kanalisation', state: 'med', note: 'Se D1' }], printed,
    sources: [{ d: 'D4', p: 2, q: 'Elslutbleck ansluts', line: 0, endLine: 0, name: '', boxes: [], ar: 1.414, ocr: false }],
  }) as unknown as Review
  const b = reviewed(before, review(['D4', 'D16']))
  expect([b.posts[0].name, b.posts[0].basis, b.flags[0].title]).toEqual(['Elslutbleck dörr D4', 'Uttag redovisade på planritning Rambeskrivning el', 'Brandlarm saknas i Rambeskrivning el'])
  expect([b.products[0].name, b.products[0].data, b.products[0].q]).toEqual(['Armatur ur Rambeskrivning el', 'D16 rad 1', 7])
  expect([b.checklist[0].label, b.checklist[0].note, b.checklist[0].state]).toEqual(['Rambeskrivning el kanalisation', 'Se Rambeskrivning el', 'med'])
  // a reading with no checkpoint says nothing of what its tender prints: its codes stay, its figures are the server's
  const old = reviewed(before, review(null))
  expect([old.posts[0].basis, old.products[0].name, old.products[0].q, old.checklist[0].state]).toEqual(['Uttag redovisade på planritning D1', 'Armatur ur D1', 7, 'med'])
})
