/** Search over one project: its posts, the tender text the result holds, and its questions and risks. Pure functions. */
import type { LinesFile, ProjectBundle, Rect, Ref } from '../types/bundle'
import type { Cited } from '../types/review'
import type { GlyphKind } from '../ui/level'
import { anbudLists } from './truth'
import { fmtNum, plural } from './format'

const flat = (s: string) => s.replace(/\s+/g, ' ').trim()
export const normQ = (s: string) => flat(s).toLocaleLowerCase('sv')
const has = (hay: string | undefined, q: string) => !!hay && hay.toLocaleLowerCase('sv').includes(q)

export interface Cut { pre: string; mid: string; post: string }
/** Excerpt around the first match: up to 70 characters before and 110 after. */
export function cut(t: string, q: string): Cut {
  const i = t.toLocaleLowerCase('sv').indexOf(q)
  if (i < 0) return { pre: t.slice(0, 180), mid: '', post: '' }
  const a = Math.max(0, i - 70)
  const end = i + q.length + 110
  return { pre: (a > 0 ? '…' : '') + t.slice(a, i), mid: t.slice(i, i + q.length), post: t.slice(i + q.length, end) + (end < t.length ? '…' : '') }
}

/** A piece of the tender's text on one page, with its boxes and its lines there; next is the following printed line,
 * shown after a short one and never searched as part of it. */
export interface TextLine { d: string; p: number; t: string; boxes: Rect[]; q?: string; line?: number; endLine?: number; next?: string }
/** The text a search reads: what the result keeps of the tender. */
export type Corpus = TextLine[]

/** Every printed line of a run this browser keeps; a short line shows the next one as context. */
export function linesCorpus(b: ProjectBundle, files: Record<string, LinesFile>): Corpus {
  const lines: TextLine[] = []
  for (const d of b.docs) files[d.id]?.forEach((pg, pi) => pg.forEach((ln, li) => {
    const [x, y, w, h, t] = ln
    const left = Math.max(0, x - 0.6)
    lines.push({ d: d.id, p: pi + 1, t, next: t.length < 70 ? pg[li + 1]?.[4] : undefined, line: li + 1, endLine: li + 1, boxes: [[left, Math.max(0, y - 0.35), Math.min(100 - left, w + 1.2), h + 0.7]] })
  }))
  return lines
}

/** A private reading keeps the quotes of its final citations and no other text of the tender. */
export const quotesCorpus = (sources: Cited[]): Corpus =>
  [...new Map(sources.map((s) => [JSON.stringify([s.d, s.p, s.line, s.endLine, s.q]), s])).values()]
    .map((s) => ({ d: s.d, p: s.p, t: flat(s.q), boxes: s.boxes, q: s.q, line: s.line, endLine: s.endLine }))

const meet = (a: Rect, c: Rect) => a[0] < c[0] + c[2] && c[0] < a[0] + a[2] && a[1] < c[1] + c[3] && c[1] < a[1] + a[3]
/** A source overlaps a line where their lines meet on the page, or where its boxes meet the line's on a page with
 * no text layer. */
const overlaps = (r: Ref, l: TextLine) => r.d === l.d && r.p === l.p && (r.line != null && l.line != null
  ? r.line <= (l.endLine ?? l.line) && l.line <= (r.endLine ?? r.line)
  : !!r.r?.some((a) => l.boxes.some((c) => meet(a, c))))

export interface LineHit extends TextLine { cut: Cut; linked: boolean }
/** A question to the client or a risk, as Anbud lists them (lib/truth.ts anbudLists). */
export interface AskHit { sel: string; tag: string; glyph: GlyphKind; cut: Cut }
export interface Results {
  posts: { nr: string; cut: Cut }[]
  lines: LineHit[]
  asks: AskHit[]
  nLines: number
  pages: number
  linked: number
}

export function search(b: ProjectBundle, query: string, corpus: Corpus): Results {
  const q = normQ(query)
  const out: Results = { posts: [], lines: [], asks: [], nLines: 0, pages: 0, linked: 0 }
  if (q.length < 2) return out
  for (const p of b.posts) {
    const hay = [p.nr, p.name, p.note, p.basis, p.ingar, p.norm?.label, p.norm?.code].filter(Boolean).join(' · ')
    if (has(hay, q) && out.posts.length < 6) out.posts.push({ nr: p.nr, cut: cut(has(p.name, q) ? p.name : hay, q) })
  }
  const lists = anbudLists(b)
  const asks: AskHit[] = [
    ...lists.fragor.map((x, i) => ({ x, tag: `Fråga ${i + 1}`, glyph: 'half' as const })),
    ...lists.forbehall.map((x) => ({ x, tag: 'Risk', glyph: 'x' as const })),
  ].filter(({ x }) => has(`${x.title} ${x.desc ?? ''}`, q)).map(({ x, tag, glyph }) => ({ sel: x.sel, tag, glyph, cut: cut(has(x.title, q) ? x.title : flat(`${x.title} ${x.desc ?? ''}`), q) }))
  out.asks = asks.slice(0, 5)

  // a line is linked to the calculation where a source of a post, question or risk overlaps it (map §10, §20)
  const sources = [...b.posts.flatMap((p) => [...p.refs, ...(p.qtyRefs ?? [])]), ...[...lists.fragor, ...lists.forbehall].flatMap((x) => x.refs)]
  const pages = new Map<string, boolean>()
  for (const l of corpus) {
    if (!has(l.t, q)) continue
    out.nLines++
    const linked = sources.some((r) => overlaps(r, l))
    const key = JSON.stringify([l.d, l.p])
    pages.set(key, pages.get(key) || linked)
    if (out.lines.length < 40) out.lines.push({ ...l, cut: cut(l.next ? `${l.t} ${l.next}` : l.t, q), linked })
  }
  out.pages = pages.size
  out.linked = [...pages.values()].filter(Boolean).length
  return out
}

/** The grey line over the results. Its pages are those of the text the result keeps: on a private reading the quotes of
 * its final citations, never a guess at the pages it did not cite. */
export function coverage(r: Results, query: string): string {
  if (!r.posts.length && !r.nLines && !r.asks.length) return 'Inga träffar. Prova ett annat ord.'
  if (!r.nLines) return 'Ingen träff i underlagets text.'
  const unlinked = r.pages - r.linked
  return `"${flat(query)}" finns på ${plural(r.pages, 'sida', 'sidor')} i underlaget. `
    + (unlinked ? `${fmtNum(r.linked)} av dem är kopplade till kalkylen. ${plural(unlinked, 'sida saknar', 'sidor saknar')} koppling.` : 'Alla är kopplade till kalkylen.')
}
