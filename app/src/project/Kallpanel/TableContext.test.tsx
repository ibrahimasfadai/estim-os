// @ts-ignore bun:test types are not installed for the app tsconfig
import { expect, test } from 'bun:test'
import { renderToStaticMarkup } from 'react-dom/server'
import type { Krav } from '../../types/bundle'
import { TableContext } from './TableContext'

const cell = { d: 'A', p: 2, line: 8, endLine: 8, q: 'Monteras i hall.' }
const item: Krav = {
  cat: 'arbete', id: 'k1', text: 'Montera X1', status: 'kalkyl', refs: [cell],
  rowContext: { ...cell, line: 5, q: 'X1\nExempelvara\n20 W\nMonteras i hall.' },
}
const render = (rows: Krav[]) => renderToStaticMarkup(<TableContext rows={rows} open={() => {}} short={() => 'Bilaga'} />)

test('a shared table row appears once and keeps its page, variant and responsibility separate', () => {
  const html = render([item, { ...item, id: 'k2', cat: 'material' }])
  expect(html.split('Exempelvara')).toHaveLength(2)
  for (const piece of ['X1', '20 W', 'Bilaga s. 2', 'leveransansvar', 'Monteras i hall.']) expect(html).toContain(piece)
  expect(html).not.toContain('Montera X1')
})

test('old and unsourced requirements never acquire a table excerpt', () => {
  for (const row of [{ ...item, rowContext: undefined }, { ...item, refs: [] }, { ...item, refs: [{ ...cell, p: 3 }] }]) {
    expect(render([row])).toBe('')
  }
})
