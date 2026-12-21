// bun test injects describe/test/expect as globals; declared here so the app tsconfig (no bun types) stays clean.
declare const describe: (name: string, fn: () => void) => void
declare const test: (name: string, fn: () => void) => void
declare const expect: (v: unknown) => { toBe(x: unknown): void; toEqual(x: unknown): void; toBeNull(): void }
import type { Doc, Flag, LinesFile, Post, ProjectBundle } from '../types/bundle'
import type { Cited } from '../types/review'
import { coverage, linesCorpus, quotesCorpus, search } from './search'

const doc = (id: string, pages: number): Doc => ({ id, name: id, short: id, group: 'EL', type: '', file: `${id}.pdf`, kind: 'pdf', view: 'page', relevant: true, pages: Array.from({ length: pages }, () => ({ status: 'read' as const, summary: '' })) })
const post = (nr: string, name: string, d: string, p: number, line = 1): Post => ({ nr, sec: '1', name, q: 1, unit: 'st', t: 1, lvl: 'B', refs: [{ d, p, q: name, line, endLine: line }] })
const flag = (id: string, kind: Flag['kind'], title: string, internal = false, refs: Flag['refs'] = []): Flag => ({ id, kind, title, desc: '', refs, posts: [], internal })

function bundle(o: Partial<ProjectBundle> = {}): ProjectBundle {
  return {
    meta: { id: 'x', name: 'T', client: 'K', kind: '', deadline: '', contract: '', role: '', status: '', kpi: { label: 'st', count: 1 }, addedAt: '' },
    files: [], docs: [doc('D1', 3)], sections: [{ k: '1', name: 'Ett' }], posts: [post('1.1', 'Kabelstege', 'D1', 1)], settings: [], crew: { mont: 1, hoursPerWeek: 40 },
    flags: [], krav: [], checklist: [], tables: [], products: [], overview: { scopeIn: [], scopeOut: [], lead: '' },
    reading: { rows: [], steps: [], summary: [] }, fill: [], anbud: { title: 'Anbud', docTitle: '', recipient: '', sections: [], exports: [] },
    copy: {}, search: { suggest: [] }, ...o,
  }
}
const cited = (d: string, p: number, q: string, line = 1, endLine = 2): Cited => ({ d, p, line, endLine, q, name: `${d}-${p}.webp`, boxes: [[10, 20, 30, 2]], ar: 1.4, ocr: false })
const line = (t: string): LinesFile[number][number] => [10, 10, 50, 2, t]

describe('a private reading: the quotes of its final citations', () => {
  // a post cites lines 1-2 of page 1; a question cites line 5 of page 2; a requirement quotes lines 1-2 of page 2
  const b = bundle({ posts: [post('1.1', 'Kabelstege förzinkad', 'D1', 1), post('2.1', 'Jordning', 'D1', 3, 9)], flags: [flag('F1', 'motstrid', 'Kabeltyp går isär', false, [{ d: 'D1', p: 2, q: 'Kabel EKK', line: 5, endLine: 5 }])] })
  const corpus = quotesCorpus([cited('D1', 1, 'Kabelstege förzinkad\ninkl skarv'), cited('D1', 2, 'Brandtätning av\ngenomföringar'), cited('D1', 2, 'Brandtätning av\ngenomföringar'), cited('D1', 2, 'Kabel EKK i tak', 5, 5)])

  test('a word of a quote is found on its page with its boxes, across the line break, once per quote', () => {
    const r = search(b, 'av genomföringar', corpus)
    expect(r.nLines).toBe(1)
    expect([r.lines[0].d, r.lines[0].p, r.lines[0].boxes]).toEqual(['D1', 2, [[10, 20, 30, 2]]])
  })

  test('a quote is linked where a source of a post or a question overlaps it, not for sharing a page with one', () => {
    const linked = (q: string) => search(b, q, corpus).lines.map((l) => l.linked)
    expect(linked('förzinkad')).toEqual([true])
    expect(linked('ekk')).toEqual([true])
    expect(linked('brandtätning')).toEqual([false])
  })

  test('the pages are counted over the quotes the result keeps', () => {
    expect(coverage(search(b, 'kabel', corpus), 'kabel')).toBe('"kabel" finns på 2 sidor i underlaget. Alla är kopplade till kalkylen.')
    expect(coverage(search(b, 'av', corpus), 'av')).toBe('"av" finns på 1 sida i underlaget. 0 av dem är kopplade till kalkylen. 1 sida saknar koppling.')
    expect(coverage(search(b, 'jordning', corpus), 'jordning')).toBe('Ingen träff i underlagets text.')
    expect(coverage(search(b, 'zzqx', corpus), 'zzqx')).toBe('Inga träffar. Prova ett annat ord.')
  })

  test('one character searches nothing', () => {
    expect(search(b, 'k', corpus)).toEqual({ posts: [], lines: [], asks: [], nLines: 0, pages: 0, linked: 0 })
  })
})

describe('a run with every printed line', () => {
  const b = bundle()
  const corpus = linesCorpus(b, { D1: [[line('Kabel EKK 3G1,5')], [line('Kabel FK till pump'), line('Kabel i mark')], [line('Belysning')]] })

  test('the pages the word stands on, and how many a source of the calculation overlaps', () => {
    expect(coverage(search(b, 'kabel', corpus), 'kabel')).toBe('"kabel" finns på 2 sidor i underlaget. 1 av dem är kopplade till kalkylen. 1 sida saknar koppling.')
    expect(coverage(search(b, 'ekk', corpus), ' EKK ')).toBe('"EKK" finns på 1 sida i underlaget. Alla är kopplade till kalkylen.')
  })

  test('a word is found on its own printed line, the next line shown after a short one', () => {
    const r = search(b, 'mark', corpus)
    expect(r.lines.map((l) => [l.p, l.line])).toEqual([[2, 2]])
    expect(search(b, 'pump', corpus).lines[0].cut).toEqual({ pre: 'Kabel FK till ', mid: 'pump', post: ' Kabel i mark' })
  })

  test('a post found where the text has no hit', () => {
    const r = search(b, 'stege', corpus)
    expect(r.posts.map((p) => p.nr)).toEqual(['1.1'])
    expect(coverage(r, 'stege')).toBe('Ingen träff i underlagets text.')
  })
})

describe('questions and risks', () => {
  test('what is asked of the client is a numbered question, a note a risk, and an internal check neither', () => {
    const b = bundle({ flags: [flag('F1', 'motstrid', 'Kabeltyp i tak går isär'), flag('F2', 'saknas', 'Kabelritning saknas'), flag('F3', 'notering', 'Kabel får ej brytas'), flag('F4', 'notering', 'Kabel S1 kontrolleras', true)] })
    const r = search(b, 'kabel', [])
    expect(r.asks.map((x) => [x.tag, x.sel])).toEqual([['Fråga 1', 'f:F1'], ['Fråga 2', 'f:F2'], ['Risk', 'f:F3']])
  })
})
