// bun test src/export/model.test.ts
// Guard: the model of the calculation file holds no kronor, whatever sums the tender's form prints.
// @ts-ignore bun's test runner types are not part of the app's tsconfig
import { describe, expect, test } from 'bun:test'
import { emptyProj } from '../state/store'
import { computeCalc } from '../lib/calc'
import { invented } from '../project/invented'
import { anbudModel, fmtTyped, parseTyped } from './model'

/** A kronor amount: digits followed by kr / kronor / SEK / :- (also tkr, Mkr), or "kr 1 000". */
const KRONOR = /\d[\d\s\u00A0\u202F.,]*\s*(?:[mtk]?kr|kronor|sek|:-)(?![\p{L}\d])|(?<![\p{L}])kr\.?\s*\d/iu

/** Walk every string in the model with its path. */
function strings(v: unknown, path = '$', out: [string, string][] = []): [string, string][] {
  if (typeof v === 'string') out.push([path, v])
  else if (Array.isArray(v)) v.forEach((x, i) => strings(x, `${path}[${i}]`, out))
  else if (v && typeof v === 'object') for (const [k, x] of Object.entries(v)) strings(x, `${path}.${k}`, out)
  return out
}

describe('AnbudDocModel kronor guard', () => {
  test('no kronor, with a sum in the form and the hours and quantities changed', () => {
    expect(strings(invented).some(([, s]) => KRONOR.test(s))).toBe(true)
    for (const st of [emptyProj(), { ...emptyProj(), overrides: { '1.3': { q: 80 }, '6.3': { t: 1 } } }]) {
      expect(strings(anbudModel(invented, computeCalc(invented, st))).filter(([, s]) => KRONOR.test(s))).toEqual([])
    }
  })

  test('the guard itself catches kronor', () => {
    for (const s of ['1 234 kr', '500 000 kronor', '12,5 tkr', '3 Mkr', '100:-', 'kr 400', '144 450 kr']) expect(KRONOR.test(s)).toBe(true)
    for (const s of ['4 334 h', 'kr/tim', 'Pris inkl. moms', '0,55 h per st', 'Elektriker kr/tim', 'E-BSK s. 13', 's. 13 kräver kostnad', '12 krav i beskrivningen']) expect(KRONOR.test(s)).toBe(false)
  })
})

describe('typed number formatting', () => {
  test('thousands with no-break space, decimal comma', () => {
    expect(fmtTyped('1234567', 'price')).toBe('1\u00A0234\u00A0567')
    expect(fmtTyped('1\u202F234 567', 'price')).toBe('1\u00A0234\u00A0567')
    expect(fmtTyped('12,5', 'pct')).toBe('12,5')
    expect(fmtTyped('1234.5', 'number')).toBe('1\u00A0234,5')
    expect(fmtTyped('', 'price')).toBe('')
    expect(fmtTyped('Företag', 'text')).toBe('Företag')
    expect(parseTyped('1\u00A0234\u202F567')).toBe(1234567)
    expect(parseTyped('12,5')).toBe(12.5)
    expect(Number.isNaN(parseTyped(''))).toBe(true)
  })
})
