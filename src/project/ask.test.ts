// @ts-ignore bun:test types are not installed for the app tsconfig
import { describe, expect, test } from 'bun:test'
import { askParse } from './ask'

describe('askParse', () => {
  test('montörer', () => expect(askParse('Räkna med 3 montörer')).toEqual({ kind: 'mont', n: 3 }))
  test('option', () => expect(askParse('ta med option A')?.kind).toBe('reply'))
  test('empty', () => expect(askParse('  ')).toBeNull())
})
