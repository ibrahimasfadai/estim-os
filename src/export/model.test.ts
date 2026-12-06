// bun test src/export/model.test.ts
// Guard: the AnbudDocModel holds no kronor except what the estimator typed and AF terms quoted verbatim.
// @ts-ignore bun's test runner types are not part of the app's tsconfig
import { describe, expect, test } from 'bun:test'
import type { ProjectBundle } from '../types/bundle'
import { emptyProj, type ProjState } from '../state/store'
import { computeCalc } from '../lib/calc'
import { anbudModel, fmtTyped, parseTyped, questionsDeadlineText } from './model'
import kolven from '../projects/kolven'
import ekorren from '../projects/ekorren'
import fageln from '../projects/fageln'

const BUNDLES: [string, ProjectBundle][] = [['kolven', kolven], ['ekorren', ekorren], ['fageln', fageln]]

/** A kronor amount: digits followed by kr / kronor / SEK / :- (also tkr, Mkr), or "kr 1 000". */
const KRONOR = /\d[\d\s\u00A0\u202F.,]*\s*(?:[mtk]?kr|kronor|sek|:-)(?![\p{L}\d])|(?<![\p{L}])kr\.?\s*\d/iu

/** Walk every string in the model with its path. */
function strings(v: unknown, path = '$', out: [string, string][] = []): [string, string][] {
  if (typeof v === 'string') out.push([path, v])
  else if (Array.isArray(v)) v.forEach((x, i) => strings(x, `${path}[${i}]`, out))
  else if (v && typeof v === 'object') for (const [k, x] of Object.entries(v)) strings(x, `${path}.${k}`, out)
  return out
}

/** Paths that may carry kronor: typed field values and verbatim quotes. */
function allowed(model: ReturnType<typeof anbudModel>, path: string): boolean {
  if (/^\$\.sections\[\d+\]\.quote\.text$/.test(path)) return true
  if (/^\$\.terms\[\d+\]\.quote$/.test(path)) return true
  const m = path.match(/^\$\.sections\[(\d+)\]\.fields\[(\d+)\]\.value$/)
  if (m) return model.sections[+m[1]].fields[+m[2]].typed
  return false
}

function typedState(b: ProjectBundle): ProjState {
  const st = emptyProj()
  let n = 1
  for (const s of b.anbud.sections) for (const f of s.fields ?? []) {
    if (f.kind === 'price') st.anbud[f.id] = String(1234567 * n++)
    else if (f.kind === 'number') st.anbud[f.id] = '12'
    else if (f.kind === 'pct') st.anbud[f.id] = '8,5'
    else if (f.kind === 'text') st.anbud[f.id] = `Ifyllt ${f.label}`
  }
  return st
}

describe('AnbudDocModel kronor guard', () => {
  for (const [id, b] of BUNDLES) {
    test(`${id}: no kronor outside typed values and quotes (empty form)`, () => {
      const calc = computeCalc(b, emptyProj())
      const model = anbudModel(b, calc, emptyProj())
      const bad = strings(model).filter(([p, s]) => KRONOR.test(s) && !allowed(model, p))
      expect(bad).toEqual([])
      // nothing is prefilled in a price field
      for (const s of model.sections) for (const f of s.fields) if (f.kind === 'price') expect(f.value).toBe('')
    })

    test(`${id}: typed prices print as typed, and nothing else gains kronor`, () => {
      const st = typedState(b)
      const calc = computeCalc(b, st)
      const model = anbudModel(b, calc, st)
      const bad = strings(model).filter(([p, s]) => KRONOR.test(s) && !allowed(model, p))
      expect(bad).toEqual([])
      for (const s of model.sections) for (const f of s.fields) {
        if (f.kind === 'readonly') continue
        expect(f.typed).toBe(true)
        expect(f.value).toBe(fmtTyped(st.anbud[f.id], f.kind))
        if (f.kind === 'price') expect(parseTyped(f.value)).toBe(parseTyped(st.anbud[f.id]))
      }
    })

    test(`${id}: readonly fields carry no price`, () => {
      for (const s of b.anbud.sections) for (const f of s.fields ?? []) {
        if (f.kind === 'price') expect(f.value ?? '').toBe('')
        if (f.kind === 'readonly') expect(KRONOR.test(f.value ?? '')).toBe(false)
      }
    })
  }

  test('the guard itself catches kronor', () => {
    for (const s of ['1 234 kr', '500 000 kronor', '12,5 tkr', '3 Mkr', '100:-', 'kr 400', '144 450 kr']) expect(KRONOR.test(s)).toBe(true)
    for (const s of ['4 343 h', 'kr/tim', 'Pris inkl. moms', '0,55 h per st', 'Elektriker kr/tim', 'E-BSK s. 13', 's. 13 kräver kostnad', '12 krav i beskrivningen']) expect(KRONOR.test(s)).toBe(false)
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
  test('questions deadline text', () => {
    const now = new Date('2026-12-07T10:00:00')
    expect(questionsDeadlineText('2026-12-07', now)).toBe('Sista dag för frågor: idag, 7 dec')
    expect(questionsDeadlineText('2026-12-18', now)).toBe('Sista dag för frågor: 18 dec, om 11 dagar')
    expect(questionsDeadlineText('2026-11-19', now)).toBe('Sista dag för frågor var 19 nov')
  })
})
