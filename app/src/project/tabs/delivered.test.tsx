// What a finished private reading shows on Översikt, Moment, Leveranskrav, Inköpslista, Mängdunderlag, Anbud, Frågor och
// risker and Inställningar, and the links from Leveranskrav into Frågor och risker, from a stored bundle and the figures
// the server calculated for it.
// bun test injects describe/test/expect as globals; declared here so the app tsconfig (no bun types) stays clean.
interface Expect { toEqual(x: unknown): void; toContain(x: unknown): void }
declare const describe: (name: string, fn: () => void) => void
declare const test: (name: string, fn: () => void) => void
declare const expect: (v: unknown) => Expect & { not: Expect }
import { readFileSync } from 'node:fs'
import type { ComponentType } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter } from 'react-router'
import type { Post, ProjectBundle } from '../../types/bundle'
import type { Review } from '../../types/review'
import { projectTabs, tabOpen } from '../../app/nav'
import { useReadings } from '../../app/readings'
import { reviewCalc } from '../../lib/calc'
import { emptyProj } from '../../state/store'
import { ProjectContext, type ProjectCtx } from '../context'
import { withCounts } from '../invented'
import Anbud from './Anbud'
import Fragor, { asksOf, frLists } from './Fragor'
import Inkop from './Inkop'
import Installningar from './Installningar'
import Krav from './Krav'
import Mangder from './Mangder'
import Moment from './Moment'
import { ExportDialog } from '../ExportDialog'
import { ContextCard } from '../Kallpanel/ContextCard'
import { BeforeCard, GrundCard } from './parts/ov-before'
import { CrewCard, HoursCard } from './parts/ov-hours'

const stored = (slug: string): ProjectBundle =>
  JSON.parse(readFileSync(new URL(`../../../e2e-live/runs/${slug}/20260101-120000/bundle.json`, import.meta.url), 'utf8'))

/** The server's answer for a private reading of b: each post with the hours given, and the total. */
function answer(b: ProjectBundle, hours: Record<string, number>, total: number): Review {
  return {
    role: 'owner', revision: 'r1', approved: false, attempt: 'a1', blocked: [], hours: total,
    posts: b.posts.map((p) => ({ ...p, h: hours[p.nr] ?? 0, included: true, corrected: false, whole: false, original: p.q, missing: false })),
    products: b.products, sources: [], history: [], name: b.meta.name, krav: b.krav, flags: b.flags, checklist: b.checklist,
  }
}

function show(Tab: ComponentType, b: ProjectBundle, review: Review | null, edits: ProjectCtx['edits'] = 'quantity', sel: string | null = null) {
  const calc = reviewCalc(b, review ?? answer(b, {}, 0))
  const ctx: ProjectCtx = {
    id: b.meta.id, b, m: { id: b.meta.id, docs: {} }, files: null, st: emptyProj(), calc,
    doc: (d) => b.docs.find((x) => x.id === d), sel, select: () => {}, fold: () => {}, target: null, openRef: () => {},
    review, edits, correct: () => {}, reload: async () => {}, saved: async () => null,
  }
  return renderToStaticMarkup(<MemoryRouter><ProjectContext.Provider value={ctx}><Tab /></ProjectContext.Provider></MemoryRouter>)
}

/** The element a test id marks, from its opening tag to the end of its first text. */
function tag(html: string, id: string) {
  const at = html.indexOf(`data-testid="${id}"`)
  return at < 0 ? '' : html.slice(html.lastIndexOf('<', at), html.indexOf('</', at))
}

/** Each row whose test id starts with prefix, by the rest of its id, up to the next such row. */
const rowsOf = (html: string, prefix: string): Record<string, string> =>
  Object.fromEntries(html.split(`data-testid="${prefix}`).slice(1).map((s) => [s.slice(0, s.indexOf('"')), s]))

/** The result with every row that lacked a post linked to one and no row a question, so Leveranskrav opens on Alla. */
const linked = (b: ProjectBundle): ProjectBundle =>
  ({ ...b, krav: b.krav.map((k) => (k.status === 'fraga' || k.status === 'kalkyl' ? { ...k, status: 'kalkyl', posts: k.posts?.length ? k.posts : ['1.1'] } : k)) })

describe('a finished private reading', () => {
  test('opens with the prototype tabs, and Frågor och risker in no navigation', () => {
    expect(projectTabs(true).map((t) => t.label)).toEqual([
      'Översikt', 'Underlag', 'Leveranskrav', 'Moment', 'Inköpslista', 'Mängdunderlag', 'Anbud', 'Inställningar',
    ])
    expect([tabOpen('fragor', true), tabOpen('fragor', false)]).toEqual([true, false])
  })

  test('the posts estim could not count stand at each total and over the files, and none reads as assumed or without a quantity', () => {
    const All = () => <><HoursCard /><CrewCard /><GrundCard /><Installningar /><ExportDialog open onClose={() => {}} />
      {['s:1', 'p:1.1'].map((sel) => <ContextCard key={sel} sel={sel} shown={null} onPulse={() => {}} sectionRefs={[]} />)}</>
    const b = stored('brf-lonnen')
    const lost = (ps: Post[]) => ps.map((p) => ({ ...p, lvl: 'EXT' as const, q: null, unit: '', outside: undefined, pctOf: undefined }))
    useReadings.getInitialState().editable[b.meta.id] = true // the dialog opens for those who may edit
    const part = show(All, { ...b, posts: [...lost(b.posts.slice(0, 1)), ...b.posts.slice(1)] }, null)
    expect(part.split('2 poster utanför kalkylen').length).toEqual(4)
    expect(part).toContain('Kalkyl i Excel')
    const none = show(All, { ...b, posts: lost(b.posts) }, null)
    expect(tag(none, 'ov-total')).toContain('–')
    expect(none).toContain('Visa leveranskrav')
    expect(tag(none, 'in-total')).toContain('–')
    for (const gone of ['Ladda ner', 'utanför kalkylen', 'veckor', 'Saknar mängd', 'bekräftade', 'Antalet', 'Utanför timmar']) expect(none).not.toContain(gone)
  })

  test('Mängdunderlag shows each table the reading wrote', () => {
    const b = stored('kv-lyktan')
    const html = show(Mangder, b, answer(b, {}, 0))
    expect(html).toContain('Antal som kalkylen bygger på')
    expect(html).toContain('Armaturer A2')
    expect(html).not.toContain('Inga mängder')
    // the pipeline's register of measures without a post is left out, and a run this browser keeps still shows it
    const register = { id: 'observations', title: 'Mått utan kalkylpost', cols: [{ k: 'what', label: 'Uppgift' }, { k: 'use', label: 'Bedömning' }], rows: [{ id: 't1', cells: { what: 'Kabelstege', use: 'Kontrollera' } }] }
    const withRegister = { ...b, tables: [...b.tables, register] }
    expect(show(Mangder, withRegister, answer(withRegister, {}, 0))).not.toContain('Mått utan kalkylpost')
    expect(show(Mangder, withRegister, null, 'all')).toContain('Mått utan kalkylpost')
  })

  test('Mängdunderlag lists what the drawings print beside each post, and how many of each label once a post is opened', () => {
    const b = withCounts({ 6.1: { taken: true, labels: { L2: { 'e301:1': 35 } } }, 6.3: { taken: true, labels: { A10t: { 'e301:1': 5 }, A7t: { 'e301:1': 59, 'el:2': 7 } } } })
    const read = (sel: string | null) => [...show(Mangder, b, answer(b, {}, 0), 'quantity', sel).split('data-testid="ma-drawn"')[1].split('</section>')[0].matchAll(/>([^<>]+)</g)].map((m) => m[1])
    const rows = ['6.1', 'Armatur vid entré', '35', '35', '6.3', 'Armatur i trapphus', '60', '71']
    expect(read(null)).toEqual(['Räknat ur ritning', '2 poster', 'Vad', 'Antal', 'Ritningen visar', ...rows])
    expect(read('p:6.3').slice(5)).toEqual([...rows, 'A7t', '66', 'A10t', '5'])
    expect(show(Mangder, b, answer(b, {}, 0)).split('Räknat ur ritning').length).toEqual(2) // not among the reading's own tables too
    const alone = { ...b, tables: b.tables.slice(-1) }
    expect(show(Mangder, alone, answer(alone, {}, 0))).not.toContain('Inga mängder')
  })

  test('Anbud has no prices and none can be set, so it says so and offers nothing to press', () => {
    const stock = stored('brf-lonnen')
    const b = { ...stock, flags: [...stock.flags, { id: 'checkbox-1', kind: 'notering' as const, internal: true, title: 'Kryssruta', desc: '', posts: [], refs: [] }] }
    const html = show(Anbud, b, answer(b, {}, 0))
    expect(html).toContain('Lägg på era priser innan anbudet kan skapas.')
    expect(html).not.toContain('<button')
    for (const gone of ['Frågor till beställaren', 'Förbehåll i anbudet', 'Kryssrutor att granska']) expect(html).not.toContain(gone)
    // a run this browser keeps has its prices, so its offer is made here
    const kept = show(Anbud, b, null, 'all')
    for (const list of ['Frågor till beställaren', 'Förbehåll i anbudet', 'Kryssrutor att granska']) expect(kept).toContain(list)
    expect(kept).not.toContain('Lägg på era priser')
  })

  test('a requirement leads to each question and risk its quote shares lines with, and each opens Frågor och risker on it', () => {
    const stock = stored('brf-lonnen')
    const at = (line: number, endLine: number) => ({ d: 'D1', p: 1, line, endLine })
    const flagLines: Record<string, [number, number]> = { F1: [4, 6], F2: [30, 31], F3: [20, 20] }
    const kravLines: Record<string, [number, number]> = { K1: [6, 8], K2: [40, 40], K4: [19, 22] }
    const b = {
      ...stock,
      flags: stock.flags.map((f) => ({ ...f, refs: [at(...flagLines[f.id])] })),
      krav: stock.krav.map((k) => ({ ...k, refs: k.refs.map(() => at(...(kravLines[k.id] ?? [50, 50]))) })),
    }
    // K1 shares line 6 with the first question, and K4 line 20 with the first risk
    const all = linked(b)
    const html = show(Krav, all, answer(all, {}, 0))
    expect(tag(html, 'krav-K1-f:F1')).toContain('href="/p/brf-lonnen/fragor?sel=f%3AF1"')
    expect(tag(html, 'krav-K1-f:F1')).toContain('>Fråga 1')
    expect(tag(html, 'krav-K4-f:F3')).toContain('href="/p/brf-lonnen/fragor?sel=f%3AF3"')
    expect(tag(html, 'krav-K4-f:F3')).toContain('>Risk 1')
    expect(html.split('/fragor?sel=').length).toEqual(3)
    // a requirement that is itself a question leads to it
    const lists = frLists(b, reviewCalc(b, answer(b, {}, 0)))
    expect(asksOf(b.krav.find((k) => k.id === 'K2')!, lists)).toEqual([{ sel: 'k:K2', label: 'Fråga 3' }])
    // the link lands on the item chosen, among the risks for a risk
    const chosen = 'box-shadow:inset 2px 0 0 #17162B'
    expect(tag(show(Fragor, b, answer(b, {}, 0), 'quantity', 'f:F1'), 'fr-f:F1')).toContain(chosen)
    const risk = show(Fragor, b, answer(b, {}, 0), 'quantity', 'f:F3')
    expect(tag(risk, 'fr-f:F3')).toContain(chosen)
    expect(risk).toContain('Risk 1')
    // a run this browser keeps has no Frågor och risker, so nothing leads there
    expect(show(Krav, b, null, 'all')).not.toContain('/fragor')
  })

  test('Frågor och risker lists the questions, and the notes for the offer as risks, each with what it touches', () => {
    const b = stored('brf-lonnen')
    const calc = reviewCalc(b, answer(b, { '1.1': 9, '1.2': 12, '1.3': 4 }, 25))
    const lists = frLists(b, calc)
    expect(lists.fragor.map((q) => [q.n, q.sel, q.effect])).toEqual([
      [1, 'f:F1', { kind: 'hours', h: 12 }], [2, 'f:F2', { kind: 'hours', h: 21 }], [3, 'k:K2', { kind: 'hours', h: 4 }]])
    expect(lists.risker.map((r) => [r.n, r.sel, r.effect])).toEqual([[1, 'f:F3', { kind: 'hours', h: 9 }]])

    const none = { ...b, flags: b.flags.map((f) => (f.id === 'F1' || f.id === 'F3' ? { ...f, posts: [] } : f)) }
    const html = show(Fragor, none, answer(none, { '1.1': 9, '1.2': 12 }, 21))
    expect(html).toContain('Fråga 1')
    expect(html).toContain('Påverkar hela anbudet')
    expect(html).toContain('Påverkar 21 h')
    expect(html).toContain('Risker')
    expect(html).not.toContain('Arbete i garage i drift')
    expect(html).not.toContain('Markera som skickad')
    // a link to a risk opens the risks
    const risks = show(Fragor, none, answer(none, { '1.1': 9, '1.2': 12 }, 21), 'quantity', 'f:F3')
    expect(risks).toContain('Risk 1')
    expect(risks).toContain('Arbete i garage i drift')
    expect(risks).toContain('Ingen post i kalkylen')

    // 1.4 has no quantity, so it is outside the total and its hours are unknown, alone or beside a post that counts
    const unknown = { ...b, flags: b.flags.map((f) => (f.id === 'F1' ? { ...f, posts: ['1.4'] } : f.id === 'F2' ? { ...f, posts: ['1.1', '1.4'] } : f)) }
    const figures = answer(unknown, { '1.1': 9, '1.2': 12, '1.3': 4, '1.4': 3 }, 25)
    expect(frLists(unknown, reviewCalc(unknown, figures)).fragor.map((q) => q.effect)).toEqual([
      { kind: 'unpriced', nrs: ['1.4'] }, { kind: 'unpriced', nrs: ['1.4'] }, { kind: 'hours', h: 4 }])
    const rows = show(Fragor, unknown, figures)
    expect(rows).toContain('Påverkar 1.4 · pris saknas')
    expect(rows).not.toContain('Påverkar 0 h')
    expect(rows).not.toContain('Påverkar 9 h')
  })

  test('Inte i underlaget ends with the posts outside the total, as the Timmar card names them', () => {
    const b = stored('brf-lonnen')
    const html = show(BeforeCard, b, answer(b, { '1.2': 12, '1.3': 4 }, 25))
    const out = '+ 1 post utanför kalkylen, ≈ 1,5 h enligt schablon'
    expect(html).toContain(out)
    expect(html.indexOf(out) < html.indexOf('1 post saknar mängd')).toEqual(true)
  })

  test("Moment gives the hours outside the total as estimated, as Översikt does", () => {
    const b = stored('brf-lonnen')
    const html = show(Moment, b, answer(b, { '1.2': 12, '1.3': 4 }, 25))
    expect(html.slice(html.indexOf('data-testid="mo-options"'))).toContain('>≈ 1,5 h<')
  })

  test('Leveranskrav tags a work row a post takes as one that can change the price', () => {
    const b = linked(stored('brf-lonnen'))
    const row = rowsOf(show(Krav, b, answer(b, {}, 0)), 'krav-K')
    expect(row['1']).toContain('Kopplad till kalkylen')
    expect(row['1']).toContain('Kan påverka priset')
    // a work row the reading set aside, and a condition, are not the calculation's to price
    expect(row['5']).toContain('Laddplatserna numreras.')
    expect(row['5']).not.toContain('Kan påverka priset')
    expect(row['6']).not.toContain('Kan påverka priset')
    // Utan post i kalkylen, where the list opens while a row has no post, shows no tag
    const stock = stored('brf-lonnen')
    expect(show(Krav, stock, answer(stock, {}, 0))).not.toContain('Kan påverka priset')
  })

  test("Leveranskrav shows no reason under a row; the Källpanel's card keeps it", () => {
    const b = linked(stored('brf-lonnen'))
    const html = show(Krav, b, answer(b, {}, 0))
    expect(html).toContain('Laddplatserna numreras.')
    expect(html).not.toContain('Beställaren numrerar platserna själv.')
  })

  test('Inköpslista shows the name alone under Produkt', () => {
    const b = stored('brf-lonnen')
    const row = rowsOf(show(Inkop, b, answer(b, {}, 0)), 'inkop-P')
    expect(row['1']).toContain('Laddbox Volta Home 11 kW med fast kabel')
    expect(row['1']).not.toContain('>Home 11<')
    expect(row['2']).not.toContain('>VH 2<')
  })

  test('Inköpslista shows page links only under a known make', () => {
    const b = stored('brf-lonnen')
    const row = rowsOf(show(Inkop, b, answer(b, {}, 0)), 'inkop-P')
    expect(row['1']).toContain('Beskr. s. 1')
    expect(row['3']).toContain('Fabrikat anges inte')
    expect(row['3']).not.toContain('Beskr. s. 1')
    expect(row['4']).not.toContain('Ingen källa kopplad')
  })

  test('Inställningar shows the hours the server calculated, and no rate to save', () => {
    const b = stored('brf-lonnen')
    const rate = { ...b, posts: b.posts.map((p, i) => (i ? p : { ...p, unit: '%', pctOf: { secs: [p.sec], label: 'avsnittet' }, editableRate: true })) }
    const html = show(Installningar, rate, answer(rate, {}, 612))
    expect(html).toContain('Timmar totalt')
    expect(html).toContain('612 h')
    expect(html).not.toContain('Tillägg i kalkylen')
  })
})
