// bun test injects describe/test/expect as globals; declared here so the app tsconfig (no bun types) stays clean.
declare const describe: (name: string, fn: () => void) => void
declare const test: (name: string, fn: () => void) => void
declare const expect: (v: unknown) => { toBe(x: unknown): void; toEqual(x: unknown): void; toBeNull(): void }
import type { Doc, Flag, LinesFile, Post, ProjectBundle } from '../types/bundle'
import type { Cited } from '../types/review'
import { coverage, linesCorpus, quotesCorpus, search, suggestions } from './search'

const doc = (id: string, pages: number): Doc => ({ id, name: id, short: id, group: 'EL', type: '', file: `${id}.pdf`, kind: 'pdf', view: 'page', relevant: true, pages: Array.from({ length: pages }, () => ({ status: 'read' as const, summary: '' })) })
const post = (nr: string, name: string, d: string, p: number): Post => ({ nr, sec: '1', name, q: 1, unit: 'st', t: 1, lvl: 'B', refs: [{ d, p, q: name }] })
const flag = (id: string, kind: Flag['kind'], title: string, internal = false): Flag => ({ id, kind, title, desc: '', refs: [], posts: [], internal })

function bundle(o: Partial<ProjectBundle> = {}): ProjectBundle {
  return {
    meta: { id: 'x', name: 'T', client: 'K', kind: '', deadline: '', contract: '', role: '', status: '', kpi: { label: 'st', count: 1 }, addedAt: '' },
    files: [], docs: [doc('D1', 3)], sections: [{ k: '1', name: 'Ett' }], posts: [post('1.1', 'Kabelstege', 'D1', 1)], settings: [], crew: { mont: 1, hoursPerWeek: 40 },
    flags: [], krav: [], checklist: [], tables: [], products: [], overview: { scopeIn: [], scopeOut: [], lead: '' },
    reading: { rows: [], steps: [], summary: [] }, fill: [], anbud: { title: 'Anbud', docTitle: '', recipient: '', sections: [], exports: [] },
    copy: {}, search: { suggest: [] }, ...o,
  }
}
const cited = (d: string, p: number, q: string): Cited => ({ d, p, line: 1, endLine: 2, q, name: `${d}-${p}.webp`, boxes: [[10, 20, 30, 2]], ar: 1.4, ocr: false })
const line = (t: string): LinesFile[number][number] => [10, 10, 50, 2, t]

describe('a private reading: the quotes of its final citations', () => {
  const b = bundle()
  const corpus = quotesCorpus([cited('D1', 1, 'Kabelstege förzinkad\ninkl skarv'), cited('D1', 2, 'Brandtätning av\ngenomföringar'), cited('D1', 2, 'Brandtätning av\ngenomföringar')])

  test('a word of a quote is found on its page with its boxes, across the line break, once per quote', () => {
    const r = search(b, 'av genomföringar', corpus)
    expect(r.nLines).toBe(1)
    expect([r.lines[0].d, r.lines[0].p, r.lines[0].boxes, r.lines[0].link]).toEqual(['D1', 2, [[10, 20, 30, 2]], 'none'])
    expect(search(b, 'förzinkad', corpus).lines[0].link).toBe('post')
  })

  test('no count of pages is said, since a page where the word stands uncited is not read; no hit is said', () => {
    expect(coverage(search(b, 'förzinkad', corpus), 'förzinkad')).toBeNull()
    expect(coverage(search(b, 'kabelstege', corpus), 'kabelstege')).toBeNull()
    expect(coverage(search(b, 'zzqx', corpus), 'zzqx')).toBe('Inga träffar. Prova ett annat ord.')
  })

  test('one character searches nothing', () => {
    expect(search(b, 'k', corpus)).toEqual({ posts: [], lines: [], asks: [], nLines: 0, pages: 0, linked: 0, whole: false })
  })
})

describe('a run with every printed line', () => {
  const b = bundle()
  const corpus = linesCorpus(b, { D1: [[line('Kabel EKK 3G1,5')], [line('Kabel FK till pump'), line('Kabel i mark')], [line('Belysning')]] })

  test('the pages the word stands on, and how many a post of the calculation points at', () => {
    expect(coverage(search(b, 'kabel', corpus), 'kabel')).toBe('"kabel" finns på 2 sidor i underlaget. 1 av dem är kopplade till kalkylen. 1 sida saknar koppling.')
    expect(coverage(search(b, 'ekk', corpus), ' EKK ')).toBe('"EKK" finns på 1 sida i underlaget. Alla är kopplade till kalkylen.')
  })

  test('a post found where the text has no hit', () => {
    const r = search(b, 'stege', corpus)
    expect(r.posts.map((p) => p.nr)).toEqual(['1.1'])
    expect(coverage(r, 'stege')).toBe('Ingen träff i underlagets text.')
  })

  test('a lines file that did not load leaves no sentence that counts pages', () => {
    const short = linesCorpus(b, { D1: [[line('Kabel EKK 3G1,5')]], D2: null })
    expect(coverage(search(b, 'kabel', short), 'kabel')).toBeNull()
    expect(coverage(search(b, 'stege', short), 'stege')).toBeNull()
  })
})

describe('questions and risks', () => {
  test('what is asked of the client is a numbered question, a note a risk, and an internal check neither', () => {
    const b = bundle({ flags: [flag('F1', 'motstrid', 'Kabeltyp i tak går isär'), flag('F2', 'saknas', 'Kabelritning saknas'), flag('F3', 'notering', 'Kabel får ej brytas'), flag('F4', 'notering', 'Kabel S1 kontrolleras', true)] })
    const r = search(b, 'kabel', { lines: [], whole: false })
    expect(r.asks.map((x) => [x.tag, x.sel])).toEqual([['Fråga 1', 'f:F1'], ['Fråga 2', 'f:F2'], ['Risk', 'f:F3']])
  })
})

describe('Prova', () => {
  test("the result's own words, else the design's words that find something in this result", () => {
    expect(suggestions(bundle({ search: { suggest: ['a', 'b'] } }), { lines: [], whole: true })).toEqual(['a', 'b'])
    const b = bundle({ posts: [post('1.1', 'Håltagning i betong', 'D1', 1)] })
    expect(suggestions(b, quotesCorpus([cited('D1', 2, 'Garanti fem år')]))).toEqual(['håltagning', 'garanti'])
  })
})
