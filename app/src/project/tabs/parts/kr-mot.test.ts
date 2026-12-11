// @ts-ignore bun:test types are not installed for the app tsconfig
import { expect, test } from 'bun:test'
import ekorren from '../../../projects/ekorren'
import kolven from '../../../projects/kolven'
import { computeCalc } from '../../../lib/calc'
import { emptyProj } from '../../../state/store'
import { kravMotKalkyl } from './kr-mot'

test('Ekorren: golvvärme in every bathroom is covered by 2.2', () => {
  const r = kravMotKalkyl(ekorren, computeCalc(ekorren, emptyProj()))
  const row = r.rows.find((x) => x.nr === '2.2')
  expect(row?.ok).toBe(true)
  expect(row?.exp).toBe(`${ekorren.counts!.bad} badrum`)
  expect(r.nDev).toBe(0)
})

test('Kolven has no room counts, so no rows', () => {
  expect(kravMotKalkyl(kolven, computeCalc(kolven, emptyProj())).rows).toHaveLength(0)
})
