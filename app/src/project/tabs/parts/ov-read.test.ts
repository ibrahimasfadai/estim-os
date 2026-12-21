// @ts-ignore bun:test types are not installed for the app tsconfig
import { expect, test } from 'bun:test'
import type { Krav } from '../../../types/bundle'
import { KRAV_ST } from '../../Kallpanel/ContextCard'
import { KR_ST } from './kr-status'
import { KRAV_L, kravRows } from './ov-read'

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
