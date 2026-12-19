// @ts-ignore bun:test types are not installed for the app tsconfig
import { expect, test } from 'bun:test'
import { renderToStaticMarkup } from 'react-dom/server'
import type { Flag, Krav, Product } from '../../types/bundle'
import { MaterialLinks, PurchaseFacts } from './MaterialLinks'

const m1: Krav = { id: 'm1', text: 'Kabel', cat: 'material', status: 'kalkyl', refs: [{ d: 'D1', p: 2 }], posts: ['1'] }
const m2 = { ...m1, id: 'm2', text: 'Fäste' }
const work = { ...m1, id: 'i', cat: 'arbete', text: 'Montera' }
const p1: Product = { id: 'a', name: 'Kabel A', q: 2.5, unit: 'm', lvl: 'A', refs: [{ d: 'D2', p: 4 }], posts: ['1'], code: '', materialIds: ['m1'] }
const p2 = { ...p1, id: 'b', name: 'Fäste B', materialIds: ['m2'] }
const review = { unresolved: {}, missingMaterials: {}, unresolvedTallies: 0, undocumentedAssumptions: 1, assumedPurchases: 2 }
const render = (item: Krav | Product, products: Product[], quality = true) => renderToStaticMarkup(
  <MaterialLinks item={item} b={{ qualityReview: quality ? review : undefined, docs: [], krav: [m1, m2, work], products }} select={() => {}} />,
)

test('requirements show only their own purchases, quantities, posts and sources', () => {
  const html = render(m1, [p1, p2])
  for (const value of ['krav-product-a', 'Kabel A', '2,5 m', 'Mängd antagen', 'Post 1', 'D2']) expect(html).toContain(value)
  expect(html).not.toContain('krav-product-b')
  expect(html).not.toContain('D1')
  expect(render(m2, [p1, p2])).not.toContain('krav-product-a')
  const back = render(p1, [p1, p2])
  expect(back).toContain('product-krav-m1')
  expect(back).toContain('D1')
  expect(back).not.toContain('product-krav-m2')
  expect(back).not.toContain('D2')
})

test('split and shared purchases stay distinct, unknown counts and missing sources stay visible', () => {
  const shared: Product = { ...p2, materialIds: ['m1', 'm2'], lvl: 'SM', q: 999, refs: [] }
  const html = render(m1, [p1, shared])
  for (const value of ['krav-product-a', 'krav-product-b', 'Mängd okänd', 'Ingen kontrollerad källa']) expect(html).toContain(value)
  expect(html).not.toContain('999 m')
  const back = render(shared, [p1, shared])
  for (const value of ['product-krav-m1', 'product-krav-m2']) expect(back).toContain(value)
})

test('no links from a shared post alone, a different post, an installation or a legacy reading', () => {
  const stray = { ...p1, posts: ['2'] }
  const loose = { ...p2, materialIds: ['i'] }
  const products = [stray, loose, { ...p1, materialIds: undefined }]
  for (const row of [m1, m2, work, stray, loose]) expect(render(row, products)).not.toContain('<button')
  for (const row of [m1, p1]) expect(render(row, [p1], false)).toBe('')
})

test('only an assumed purchase with its own matching range shows an estimate', () => {
  const estimate = { q: 2.5, lo: 2, hi: 3, basis: 'Ritningens mått' }
  const facts = (p: Product) => renderToStaticMarkup(<PurchaseFacts p={p} b={{ qualityReview: review, flags: [] }} select={() => {}} />)
  const html = facts({ ...p1, estimate })
  expect(html).toContain('2–3 m')
  expect(html).toContain('Ritningens mått')
  for (const patch of [{ q: 4 }, { lvl: 'B' as const }, { estimate: { ...estimate, lo: 3 } }, { estimate: { ...estimate, basis: '' } }]) {
    expect(facts({ ...p1, estimate, ...patch })).not.toContain('product-estimate')
  }
  const missing = facts({ ...p1, q: null, refs: [] })
  expect(missing).toContain('Mängd okänd')
  expect(missing).toContain('Ingen kontrollerad källa')
})

test('a stated quantity still needs its own internal supply review, with the exact product ID and posts', () => {
  const p = { ...p1, id: '1/P1', lvl: 'B' as const }
  const flag: Flag = { id: 'supply-1/P1', internal: true, posts: p.posts, title: '', desc: '', kind: 'notering', refs: p.refs }
  const facts = (patch: Partial<Flag>, quality = true) => renderToStaticMarkup(
    <PurchaseFacts p={p} b={{ qualityReview: quality ? review : undefined, flags: [{ ...flag, ...patch }] }} select={() => {}} />,
  )
  for (const id of [flag.id, flag.id + '--']) {
    const html = facts({ id })
    for (const text of ['Mängd angiven', 'product-supply-review', 'Kontrollera leveransansvaret']) expect(html).toContain(text)
  }
  for (const patch of [{ id: 'supply-1/P10' }, { id: 'supply-1/P1-extra' }, { internal: false }, { posts: ['2'] }, { posts: ['1', '2'] }]) {
    expect(facts(patch)).not.toContain('product-supply-review')
  }
  expect(facts({}, false)).toBe('')
})
