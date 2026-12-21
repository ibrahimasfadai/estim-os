// What a finished private reading shows on Mängdunderlag, Anbud, Frågor och risker and Inställningar, from a stored
// bundle and the figures the server calculated for it.
// bun test injects describe/test/expect as globals; declared here so the app tsconfig (no bun types) stays clean.
interface Expect { toEqual(x: unknown): void; toContain(x: unknown): void }
declare const describe: (name: string, fn: () => void) => void
declare const test: (name: string, fn: () => void) => void
declare const expect: (v: unknown) => Expect & { not: Expect }
import { readFileSync } from 'node:fs'
import type { ComponentType } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter } from 'react-router'
import type { ProjectBundle } from '../../types/bundle'
import type { Review } from '../../types/review'
import { projectTabs } from '../../app/nav'
import { reviewCalc } from '../../lib/calc'
import { emptyProj } from '../../state/store'
import { ProjectContext, type ProjectCtx } from '../context'
import Anbud from './Anbud'
import Fragor, { questions } from './Fragor'
import Installningar from './Installningar'
import Mangder from './Mangder'

const stored = (slug: string): ProjectBundle =>
  JSON.parse(readFileSync(new URL(`../../../e2e-live/runs/${slug}/20260101-120000/bundle.json`, import.meta.url), 'utf8'))

/** The server's answer for a private reading of b: each post with the hours given, and the total. */
function answer(b: ProjectBundle, hours: Record<string, number>, total: number): Review {
  return {
    role: 'owner', revision: 'r1', number: 1, approved: false, attempt: 'a1', blocked: [], hours: total,
    posts: b.posts.map((p) => ({ ...p, h: hours[p.nr] ?? 0, included: true, corrected: false, whole: false, original: p.q })),
    products: b.products, sources: [], history: [], name: b.meta.name, krav: b.krav, flags: b.flags, checklist: b.checklist,
  }
}

function show(Tab: ComponentType, b: ProjectBundle, review: Review | null, edits: ProjectCtx['edits'] = 'quantity') {
  const calc = reviewCalc(b, review ?? answer(b, {}, 0))
  const ctx: ProjectCtx = {
    id: b.meta.id, b, m: { id: b.meta.id, docs: {} }, files: null, st: emptyProj(), calc, sym: {}, symCounts: {},
    doc: (d) => b.docs.find((x) => x.id === d), sel: null, select: () => {}, fold: () => {}, target: null, openRef: () => {},
    review, edits, correct: () => {}, reload: async () => {}, saved: async () => {},
  }
  return renderToStaticMarkup(<MemoryRouter><ProjectContext.Provider value={ctx}><Tab /></ProjectContext.Provider></MemoryRouter>)
}

describe('a finished private reading', () => {
  test('opens with the prototype tabs, Anbud under its own name', () => {
    const b = stored('brf-lonnen')
    expect(projectTabs({ ...b, anbud: { ...b.anbud, title: 'Anbudsformulär' } }, true).map((t) => t.label)).toEqual([
      'Översikt', 'Underlag', 'Leveranskrav', 'Moment', 'Inköpslista', 'Mängdunderlag', 'Anbud', 'Frågor och risker', 'Inställningar',
    ])
    expect(projectTabs(b, false).map((t) => t.key)).not.toContain('fragor')
  })

  test('Mängdunderlag shows each table the reading wrote', () => {
    const b = stored('kv-lyktan')
    const html = show(Mangder, b, answer(b, {}, 0))
    expect(html).toContain('Antal som kalkylen bygger på')
    expect(html).toContain('Armaturer A2')
    expect(html).not.toContain('Inga mängder')
  })

  test('Anbud has no prices, so it says so in place of the form and the lists', () => {
    const b = stored('brf-lonnen')
    const html = show(Anbud, b, answer(b, {}, 0))
    expect(html).toContain('Lägg på era priser innan anbudet kan skapas.')
    expect(html).not.toContain('Frågor till beställaren')
    expect(show(Anbud, b, null, 'all')).toContain('Frågor till beställaren')
  })

  test('Frågor och risker asks what is missing or disagrees, and each question with posts, with their hours', () => {
    const b = stored('brf-lonnen')
    const calc = reviewCalc(b, answer(b, { '1.1': 9, '1.2': 12, '1.3': 4 }, 25))
    expect(questions(b, calc, true).map((q) => [q.n, q.sel, q.h])).toEqual([[1, 'f:F1', 12], [2, 'f:F2', 21], [3, 'k:K2', 4]])

    const none = { ...b, flags: b.flags.map((f) => (f.id === 'F1' ? { ...f, posts: [] } : f)) }
    const html = show(Fragor, none, answer(none, { '1.1': 9, '1.2': 12 }, 21))
    expect(html).toContain('Fråga 1')
    expect(html).toContain('Påverkar hela anbudet')
    expect(html).toContain('Påverkar 21 h')
    expect(html).not.toContain('Markera som skickad')

    // 1.4 has no quantity, so it is outside the total and its hours are unknown, alone or beside a post that counts
    const unknown = { ...b, flags: b.flags.map((f) => (f.id === 'F1' ? { ...f, posts: ['1.4'] } : f.id === 'F2' ? { ...f, posts: ['1.1', '1.4'] } : f)) }
    const figures = answer(unknown, { '1.1': 9, '1.2': 12, '1.3': 4, '1.4': 3 }, 25)
    expect(questions(unknown, reviewCalc(unknown, figures), true).map((q) => q.h)).toEqual([null, null, 4])
    const rows = show(Fragor, unknown, figures)
    expect(rows).not.toContain('Påverkar 0 h')
    expect(rows).not.toContain('Påverkar 9 h')
  })

  test('Inställningar shows the hours the server calculated, and no price list or rate to save', () => {
    const b = stored('brf-lonnen')
    const rate = { ...b, posts: b.posts.map((p, i) => (i ? p : { ...p, unit: '%', pctOf: { secs: [p.sec], label: 'avsnittet' }, editableRate: true })) }
    const html = show(Installningar, rate, answer(rate, {}, 612))
    expect(html).toContain('Timmar totalt')
    expect(html).toContain('612 h')
    expect(html).not.toContain('Prislista')
    expect(html).not.toContain('Tillägg i kalkylen')
    const kept = show(Installningar, rate, null, 'all')
    expect(kept).toContain('Prislista')
    expect(kept).toContain('Tillägg i kalkylen')
  })
})
