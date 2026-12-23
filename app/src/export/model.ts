/**
 * AnbudDocModel: one pure model that feeds the Excel export.
 * Hours only, no kronor. model.test.ts guards this.
 */
import type { AnbudField, ProjectBundle, Ref } from '../types/bundle'
import type { CalcResult } from '../types/calc'
import { fmtDate, fmtH, fmtT } from '../lib/format'
import { refLabel } from '../lib/refs'
import { LV } from '../ui/level'
import { leftOutNote, noSourceText, origin, partialText } from '../lib/truth'

export interface ModelCalcRow {
  nr: string; sec: string; name: string
  q: number | null; unit: string; t: number; h: number
  status: string; src: string; norm: string; inTotal: boolean; outside: boolean; option?: string
}
export interface ModelMoment { k: string; name: string; h: number; B: number; R: number; A: number; I: number; posts: number }

export interface AnbudDocModel {
  project: { name: string; client: string; contract: string }
  date: string             // export date, "7 dec 2026"
  totalHours: number
  totalHoursText: string
  partial: string
  weeks: number
  mont: number
  calcRows: ModelCalcRow[]
  moments: ModelMoment[]
  files: { xlsxCalc: string }
}

/** Swedish thousands formatting for typed input: "1234567" -> "1 234 567" (no-break spaces), "12,5" stays "12,5". */
export function fmtTyped(raw: string, kind: AnbudField['kind']): string {
  const s = (raw ?? '').trim()
  if (!s) return ''
  if (kind === 'text' || kind === 'readonly') return s
  const clean = s.replace(/[\s  ]/g, '').replace('.', ',')
  const m = clean.match(/^(-?)(\d*)(,(\d*))?$/)
  if (!m) return s
  const int = (m[2] || '').replace(/^0+(?=\d)/, '')
  const grouped = int.replace(/\B(?=(\d{3})+(?!\d))/g, '\u00A0') // NBSP: Outfit has the glyph, so typed numbers keep a visible gap
  return (m[1] ? '−' : '') + grouped + (m[3] != null ? ',' + (m[4] ?? '') : '')
}
/** Parse a typed number back ("1 234,5" -> 1234.5). NaN when empty or not a number. */
export function parseTyped(s: string | undefined): number {
  if (!s) return NaN
  const c = s.replace(/[\s  ]/g, '').replace('−', '-').replace(',', '.')
  return c === '' ? NaN : Number(c)
}

const refText = (b: ProjectBundle, refs: Ref[] | undefined) => {
  const short = (d: string) => b.docs.find((x) => x.id === d)?.short ?? d
  return [...new Set((refs ?? []).map((r) => refLabel(r, short)))].join(', ')
}

export function normText(p: ProjectBundle['posts'][number]): string {
  const parts: string[] = []
  if (p.norm) parts.push(`Sektionsdata El · ${p.norm.code} ${p.norm.label} · ${fmtT(p.norm.h)} h`)
  if (p.add) parts.push(`+${fmtT(p.add.h)} h ${p.add.label}`)
  if (!parts.length && p.basis) parts.push(p.basis)
  return parts.join(' · ')
}

/** Strip characters that would make file names awkward. */
export const fileSafe = (s: string) => s.replace(/[\\/:*?"<>|]+/g, ' ').replace(/\s+/g, ' ').trim()

export function anbudModel(b: ProjectBundle, calc: CalcResult, now = new Date()): AnbudDocModel {
  const meta = b.meta
  const calcRows: ModelCalcRow[] = b.posts.map((p) => {
    const c = calc.posts[p.nr]
    const h = c ? (c.q == null ? 0 : c.q * c.t) : 0
    const lvl = c?.lvl ?? p.lvl
    const status = p.outside ? (p.option ? `Option ${p.option} · utanför kalkylen` : 'Utanför kalkylen') : (origin(lvl, c ? c.q : p.q) ?? LV[lvl]).label
    return {
      nr: p.nr, sec: p.sec, name: p.name,
      q: c?.q ?? p.q, unit: p.unit, t: c?.t ?? p.t, h: Math.round(h * 100) / 100,
      status, src: refText(b, [...(p.qtyRefs ?? []), ...p.refs]) || (noSourceText(p) ?? ''), norm: normText(p),
      inTotal: !!c?.inTotal, outside: !!p.outside, option: p.option,
    }
  })

  const moments: ModelMoment[] = calc.sections.map((s) => ({
    k: s.k, name: s.name, h: s.h, B: s.seg.B, R: s.seg.R, A: s.seg.A + s.seg.S, I: s.seg.I, posts: s.posts.length,
  }))

  return {
    project: { name: meta.name, client: meta.client, contract: meta.contract },
    date: fmtDate(now.toISOString().slice(0, 10)),
    totalHours: calc.total,
    partial: partialText(b),
    totalHoursText: [`${fmtH(calc.total)} h`, leftOutNote(b, calc)].filter(Boolean).join(' '),
    weeks: calc.weeks,
    mont: calc.mont,
    calcRows, moments,
    files: { xlsxCalc: `${fileSafe(meta.name)}.xlsx` },
  }
}

