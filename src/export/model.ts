/**
 * AnbudDocModel: one pure model that feeds every export (PDF, Excel, Word) and the Anbud tab's checks.
 * Hours only. The only kronor in the model are what the estimator typed (st.anbud) and AF terms quoted
 * verbatim (section quotes, Term.quote). model.test.ts guards this.
 */
import type { AnbudField, AnbudSpec, ProjectBundle, Ref } from '../types/bundle'
import type { CalcResult } from '../types/calc'
import type { ProjState } from '../state/store'
import { fmtDate, fmtH, fmtRange, fmtRel, fmtT } from '../lib/format'
import { refLabel } from '../lib/refs'
import { LV } from '../ui/level'

export type ExportKind = AnbudSpec['exports'][number]

export interface ModelField {
  id: string
  label: string
  kind: AnbudField['kind']
  /** What prints in the field: the typed value (formatted) or the bundle's readonly value. '' = empty field. */
  value: string
  typed: boolean
  hours?: number
  hoursText?: string
  unit?: string
  help?: string
  src?: string
}
export interface ModelSection {
  id: string; nr: number; title: string; intro?: string
  fields: ModelField[]
  lines: string[]
  quote?: { text: string; src: string }
}
export interface ModelCalcRow {
  nr: string; sec: string; name: string
  q: number | null; unit: string; t: number; h: number
  status: string; src: string; norm: string; inTotal: boolean; outside: boolean; option?: string
}
export interface ModelMoment { k: string; name: string; h: number; B: number; R: number; A: number; I: number; posts: number }
export interface ModelQuestion { n: number; text: string; why: string; impact: string; posts: string[]; src: string; sent: boolean }
export interface ModelRisk { title: string; desc: string; range: string; handling: string; posts: string[]; src: string }
export interface ModelTerm { title: string; quote: string; src: string; handling: string; note: string }

export interface AnbudDocModel {
  title: string            // "Anbud" | "Offert"
  docTitle: string
  sub: string              // line under the title
  recipient: string
  project: { name: string; client: string; kind: string; place?: string; contract: string; role: string; deadline: string; questionsDeadline?: string }
  date: string             // export date, "7 dec 2026"
  sections: ModelSection[]
  totalHours: number
  totalHoursText: string
  weeks: number
  mont: number
  calcRows: ModelCalcRow[]
  moments: ModelMoment[]
  questions: ModelQuestion[]
  risks: ModelRisk[]
  terms: ModelTerm[]
  files: { pdf: string; xlsxForm: string; xlsxCalc: string; docxQuestions: string }
}

const HANDLING: Record<string, string> = { kalkyl: 'I kalkylen', forbehall: 'Förbehåll', fraga: 'Fråga' }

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

/** Hours beside a field, live from the calc where the bundle allows it:
 * - fields whose id is an area id in Post.area: sum of post hours × share
 * - a price field that carries (nearly) all the hours: the calc total
 * - otherwise the bundle's static hours. */
/** The Post.area key a field stands for: its id, or its id ending in "-<key>" (e.g. "rp-lager"). */
export function areaKeyOf(b: ProjectBundle, f: AnbudField): string | undefined {
  const keys = new Set(b.posts.flatMap((p) => Object.keys(p.area ?? {})))
  if (keys.has(f.id)) return f.id
  for (const k of keys) if (f.id.endsWith('-' + k)) return k
  return undefined
}

export function liveHours(b: ProjectBundle, calc: CalcResult, f: AnbudField): number | undefined {
  if (f.kind === 'text') return f.hours
  const key = f.kind === 'price' ? areaKeyOf(b, f) : undefined
  let areaH = 0, hasArea = false
  if (key) for (const p of b.posts) {
    const share = p.area?.[key]
    if (share == null) continue
    hasArea = true
    const c = calc.posts[p.nr]
    if (c?.inTotal) areaH += c.h * share
  }
  if (hasArea) return areaH
  if (f.hours != null && f.kind === 'price' && calc.total > 0 && Math.abs(f.hours - calc.total) / calc.total < 0.12) return calc.total
  return f.hours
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
const fileSafe = (s: string) => s.replace(/[\\/:*?"<>|]+/g, ' ').replace(/\s+/g, ' ').trim()

export function anbudModel(b: ProjectBundle, calc: CalcResult, st: ProjState, now = new Date()): AnbudDocModel {
  const a = b.anbud
  const meta = b.meta
  const sections: ModelSection[] = a.sections.map((s, i) => ({
    id: s.id,
    nr: i + 1,
    title: s.title,
    intro: s.intro,
    fields: (s.fields ?? []).map((f): ModelField => {
      const raw = st.anbud[f.id] ?? ''
      const typed = f.kind !== 'readonly' && raw.trim() !== ''
      // A price is never prefilled: only the estimator's typed value prints.
      const value = f.kind === 'readonly' ? (f.value ?? '') : typed ? fmtTyped(raw, f.kind) : ''
      const hours = liveHours(b, calc, f)
      return {
        id: f.id, label: f.label, kind: f.kind, value, typed,
        hours, hoursText: hours != null ? `${fmtH(hours)} h` : undefined,
        unit: f.unit, help: f.help,
        src: f.src ? refText(b, [f.src]) : undefined,
      }
    }),
    lines: s.lines ?? [],
    quote: s.quote ? { text: s.quote.text, src: refText(b, [s.quote.ref]) } : undefined,
  }))

  const calcRows: ModelCalcRow[] = b.posts.map((p) => {
    const c = calc.posts[p.nr]
    const h = c ? (c.q == null ? 0 : c.q * c.t) : 0
    const status = p.outside ? (p.option ? `Option ${p.option} · utanför totalen` : 'Utanför totalen') : LV[c?.lvl ?? p.lvl].label
    return {
      nr: p.nr, sec: p.sec, name: p.name,
      q: c?.q ?? p.q, unit: p.unit, t: c?.t ?? p.t, h: Math.round(h * 100) / 100,
      status, src: refText(b, [...(p.qtyRefs ?? []), ...p.refs]), norm: normText(p),
      inTotal: !!c?.inTotal, outside: !!p.outside, option: p.option,
    }
  })

  const moments: ModelMoment[] = calc.sections.map((s) => ({
    k: s.k, name: s.name, h: s.h, B: s.seg.B, R: s.seg.R, A: s.seg.A + s.seg.S, I: s.seg.I, posts: s.posts.length,
  }))

  const postH = (nrs: string[]) => nrs.reduce((t, nr) => t + (calc.posts[nr]?.h ?? 0), 0)
  const questions: ModelQuestion[] = b.questions.map((q) => ({
    n: q.n, text: q.text, why: q.why,
    impact: q.impact ?? (q.posts.length ? `${fmtH(postH(q.posts))} h i berörda poster` : 'Hela anbudet'),
    posts: q.posts, src: refText(b, q.refs), sent: !!st.sent[q.id],
  }))
  const risks: ModelRisk[] = b.risks.map((r) => ({
    title: r.title, desc: r.desc, range: fmtRange(r.lo, r.hi), handling: HANDLING[r.handling] ?? r.handling, posts: r.posts, src: refText(b, r.refs),
  }))
  const terms: ModelTerm[] = b.terms.map((t) => ({ title: t.title, quote: t.quote, src: refText(b, [t.ref]), handling: HANDLING[t.handling] ?? t.handling, note: t.note }))

  const base = fileSafe(meta.name)
  const qd = meta.questionsDeadline
  return {
    title: a.title,
    docTitle: a.docTitle,
    sub: b.copy.anbSub ?? [meta.kind, meta.place].filter(Boolean).join(' · '),
    recipient: a.recipient,
    project: {
      name: meta.name, client: meta.client, kind: meta.kind, place: meta.place, contract: meta.contract, role: meta.role,
      deadline: fmtDate(meta.deadline),
      questionsDeadline: qd ? fmtDate(qd) : undefined,
    },
    date: fmtDate(now.toISOString().slice(0, 10)),
    sections,
    totalHours: calc.total,
    totalHoursText: `${fmtH(calc.total)} h`,
    weeks: calc.weeks,
    mont: calc.mont,
    calcRows, moments, questions, risks, terms,
    files: {
      pdf: a.docTitle.includes(meta.name) ? `${fileSafe(a.docTitle)}.pdf` : `${fileSafe(a.docTitle)} – ${base}.pdf`,
      xlsxForm: `Anbudsformulär – ${base}.xlsx`,
      xlsxCalc: `Kalkyl – ${base}.xlsx`,
      docxQuestions: `Frågor till beställaren – ${base}.docx`,
    },
  }
}

/** "Sista dag för frågor: idag, 7 dec" / "… 18 dec, om 12 dagar" / "… var 19 nov". */
export function questionsDeadlineText(iso: string | undefined, now = new Date()): string {
  if (!iso) return ''
  const rel = fmtRel(iso, now)
  if (rel === 'idag' || rel === 'imorgon') return `Sista dag för frågor: ${rel}, ${fmtDate(iso, false)}`
  if (rel.startsWith('för') || rel === 'igår') return `Sista dag för frågor var ${fmtDate(iso, false)}`
  return `Sista dag för frågor: ${fmtDate(iso, false)}, ${rel}`
}

export const EXPORT_LABEL = (kind: ExportKind, title: string): string =>
  ({ pdf: `${title} (PDF)`, 'xlsx-form': 'Anbudsformulär i beställarens format', 'xlsx-calc': 'Kalkyl (Excel)', 'docx-questions': 'Frågor till beställaren (Word)' })[kind]

