// @ts-ignore bun:test types are not installed for the app tsconfig
import { expect, test } from 'bun:test'
import { renderToStaticMarkup } from 'react-dom/server'
import { calculationHint } from '../../lib/truth'
import type { Post, Ref, Table } from '../../types/bundle'
import type { QualityReview, QuantityCalculation } from '../../types/quality'
import { Calculation, postEvidence } from './Calculation'

const refs: Ref[] = [12, 14, 15].map((line) => ({ d: 'D1', p: 2, q: 'Uttag', line, endLine: line }))
const post: Post = { nr: '1.1', name: 'Montera uttag P1', sec: '1', q: 8, unit: 'st', lvl: 'R', t: 1, refs, qtyRefs: refs }
const a = { index: 1, role: 'add' as const, action: 'Montera', item: 'uttag', spec: 'P1', unit: 'st', location: 'Rum A', what: 'Uttag A', n: 3, row: 'n7' }
const b = { ...a, index: 2, row: 'n2', what: 'Uttag B', n: 5, location: 'Rum B' }
const schedule = { ...a, index: 3, row: 'n4', role: 'check' as const, what: 'Lista', n: 8, location: 'Rum A Rum B' }
const sum: QuantityCalculation = { status: 'supported', code: 'supported', reason: '', proposed: 8, unit: 'st', total: 8, delta: 0, parts: [a, b, schedule] }
const unresolved: QuantityCalculation = { ...sum, status: 'open', code: 'scope', reason: 'Kontrollera utförandet.', total: null, delta: null }
const table: Table = {
  id: 'counts', title: '', cols: [],
  rows: sum.parts.map((p, i) => ({ id: p.row!, cells: { what: p.what, n: p.n! }, refs: [refs[i]], posts: [post.nr] })),
}
const bundle = (calc: QuantityCalculation, rows = table.rows) => ({
  tables: [{ ...table, id: 'other' }, { ...table, rows }],
  qualityReview: {
    unresolved: {}, missingMaterials: {}, unresolvedTallies: 0, undocumentedAssumptions: 0, assumedPurchases: 0, calculations: { [post.nr]: calc },
  } satisfies QualityReview,
})
const render = (calc: QuantityCalculation, q = calc.proposed, rows = table.rows) => renderToStaticMarkup(
  <Calculation check={postEvidence(post, bundle(calc, rows)).check} current={{ q, qOverridden: q !== calc.proposed }} select={() => {}} short={() => 'Beskr.'} />,
)

test('only additions enter the recorded sum, with each source on its own counts row', () => {
  const html = render(sum)
  for (const text of ['Förslag 8 st', 'Summa 3 + 5 = 8 st', 'förslaget stämde', '3 st · Montera uttag P1 · Rum A', '5 st · Montera uttag P1 · Rum B', 'Kontrollantal · adderas inte', 'Beskr. s. 2']) expect(html).toContain(text)
  expect(html).not.toContain('Nu i kalkylen')
  expect(html).not.toContain('Skillnad')
  expect(render({ ...sum, parts: [a, b] })).not.toContain('Kontrollantal')
  const other = { ...refs[0], line: 16, endLine: 16 }
  const result = postEvidence({ ...post, refs: [...refs, other] }, bundle(sum, [...table.rows].reverse()))
  expect(result.refs).toEqual([other])
  expect(result.qtyRefs).toEqual([])
  expect(result.check?.parts.map((p) => p.source)).toEqual(refs)
})

test('the difference keeps its sign and precision, and a conflicting check stays open even when the proposal matches', () => {
  const wrong = { ...sum, status: 'open' as const, code: 'delta', reason: 'Postens mängd avviker.', proposed: 9, delta: 1 }
  const html = render(wrong)
  for (const text of ['Förslag 9 st', 'Summa 3 + 5 = 8 st', 'Skillnad +1 st', wrong.reason, 'behöver granskas']) expect(html).toContain(text)
  const small = render({ ...wrong, proposed: 7.999, delta: -0.001 })
  expect(small).toContain('Förslag 7,999 st')
  expect(small).toContain('Skillnad −0,001 st')
  const conflict = render({ ...sum, status: 'open', code: 'conflict', reason: 'Kontrollantalet avviker.', parts: [a, b, { ...schedule, n: 9 }] })
  for (const text of ['9 st', 'Kontrollantalet avviker.', 'behöver granskas', 'Summa 3 + 5 = 8 st']) expect(conflict).toContain(text)
  expect(conflict).not.toContain('förslaget stämde')
})

test('roles, distinct specifications and unknowns stay visible without creating a sum or borrowing another source', () => {
  const check: QuantityCalculation = {
    ...unresolved, proposed: null, parts: [
      a, { ...b, role: 'other', spec: 'P2', action: 'Leverera' },
      { ...schedule, role: 'open', n: null, item: '', action: '', spec: '', unit: '', location: '', what: 'Extra rum' },
      { ...b, row: undefined, unit: '', n: 4, item: 'givare' },
    ],
  }
  const rows = [table.rows[0], { ...table.rows[1], refs: [] }, { ...table.rows[2], posts: ['2.2'] }]
  const html = render(check, null, rows)
  for (const text of ['Ingen säker summa', check.reason, 'Föreslagen del', 'Leverera uttag P2', 'annans del', 'Mängd okänd', 'Extra rum', 'enhet okänd', 'givare', 'Oklart om den ingår']) expect(html).toContain(text)
  expect(html).toContain('Ingen kontrollerad källa')
  const parts = postEvidence(post, bundle(check, rows)).check!.parts
  expect(parts.map((p) => p.source)).toEqual([refs[0], undefined, undefined, undefined])
  expect(parts.map((p) => p.row)).toEqual(['n7', 'n2', undefined, undefined])
  expect(html).not.toContain(' = ')
  expect(html).not.toContain('0 st')
  expect(postEvidence(post, bundle(unresolved, [])).qtyRefs).toEqual(refs)
  const shared = { ...table.rows[0], posts: ['2.2', post.nr] }
  expect(postEvidence(post, bundle(unresolved, [shared])).check?.parts[0].source).toEqual(refs[0])
})

test('an edit shows the current quantity separately and does not resolve or recalculate the original check', () => {
  const html = render(sum, 11)
  for (const text of ['Nu i kalkylen 11 st', 'ej kontrollerad', 'vid läsningen', 'Förslag 8 st', 'Summa 3 + 5 = 8 st']) expect(html).toContain(text)
  expect(html).not.toContain('Skillnad')
  const open = render(unresolved, 6)
  expect(open).toContain('behöver granskas')
  expect(open).toContain('Ingen säker summa')
})

test('only grouped posts have a calculation and special quantity hints', () => {
  const { qualityReview, tables } = bundle(sum)
  expect(calculationHint('R', qualityReview, post.nr)).toContain('summan av angivna delmängder')
  expect(calculationHint('R', qualityReview)).toContain('ritningar, tabeller eller angivna delmängder')
  expect(calculationHint('A', bundle(unresolved).qualityReview, post.nr)).toContain('Kontrollera')
  expect(calculationHint('R', qualityReview, '2.2')).toBeUndefined()
  expect(calculationHint('I', qualityReview, post.nr)).toBeUndefined()
  for (const review of [undefined, { ...qualityReview, calculations: undefined }, { ...qualityReview, calculations: {} }]) {
    const data = postEvidence(post, { tables, qualityReview: review })
    expect(data.refs).toEqual(refs)
    expect(data.qtyRefs).toEqual(refs)
    expect(renderToStaticMarkup(<Calculation check={data.check} select={() => {}} short={() => ''} />)).toBe('')
    expect(calculationHint('A', review)).toBeUndefined()
  }
})
