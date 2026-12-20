import type { Rect } from '../types/bundle'
import type { RunStatus } from './reading'

type Source = { d: string; name: string; p: number; line: number; endLine: number; q: string; boxes: Rect[]; ar: number; ocr: boolean }

export interface Preview {
  slug: string
  run_id: string
  attempt: string
  version: string
  processed: number
  total: number
  docs: { id: string; name: string; printed: boolean }[]
  rows: { text: string; refs: Source[] }[]
  tallies?: { what: string; n: number | null; how: string; countSource: boolean; refs: Source[] }[]
}

const text = (s: string) => typeof s === 'string' && !!s.trim()
const positive = (n: number) => Number.isSafeInteger(n) && n > 0

function valid(p: Preview) {
  if (!text(p.attempt) || !text(p.version) || !Number.isSafeInteger(p.processed) || !Number.isSafeInteger(p.total) ||
      p.processed < 0 || p.processed > p.total || !Array.isArray(p.rows) || !Array.isArray(p.docs)) return false
  if (!p.docs.every((d) => text(d?.id) && text(d.name) && typeof d.printed === 'boolean')) return false
  const docs = new Set(p.docs.map((d) => d.id))
  const cited = (refs: Source[]) => Array.isArray(refs) && refs.length &&
    refs.every((r) => docs.has(r?.d) && text(r.name) && text(r.q) && positive(r.p) &&
      positive(r.line) && positive(r.endLine) && r.line <= r.endLine && typeof r.ocr === 'boolean' &&
      Number.isFinite(r.ar) && r.ar > 0 && Array.isArray(r.boxes) && r.boxes.length &&
      r.boxes.every((b) => Array.isArray(b) && b.length === 4 && b.every(Number.isFinite)))
  return p.rows.every((row) => text(row?.text) && cited(row.refs)) &&
    (p.tallies === undefined || (Array.isArray(p.tallies) && p.tallies.every((t) =>
      text(t?.what) && !('text' in t) && text(t.how) && typeof t.countSource === 'boolean' &&
      (t.n === null || (Number.isFinite(t.n) && t.n >= 0)) && cited(t.refs))))
}

/** The server names the previous version only while that same snapshot is still current. Silence retires it. */
export function currentPreview(slug: string, run: string, s: RunStatus & { attempt?: string; preview?: Preview | string }, previous?: Preview): Preview | undefined {
  if (!s.running || s.run_id !== run || s.events.findLast((e) => e.step === 'run')?.event !== 'start') return
  return checkedPreview(slug, run, s, previous)
}

export function checkedPreview(slug: string, run: string, s: { attempt?: string; preview?: Preview | string }, previous?: Preview): Preview | undefined {
  const p = typeof s.preview === 'string' ? (previous?.version === s.preview ? previous : undefined) : s.preview
  if (p?.slug !== slug || p.run_id !== run || (s.attempt && p.attempt !== s.attempt)) return
  if (p === previous || valid(p)) return p
}
