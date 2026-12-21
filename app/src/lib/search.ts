/** Search over one project: its posts, the tender text the result holds, and its questions and risks. Pure functions. */
import type { LinesFile, ProjectBundle, Rect } from '../types/bundle'
import type { Cited } from '../types/review'
import type { GlyphKind } from '../ui/level'
import { pageIndex, pageKey } from '../viewers/pageIndex'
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

/** A piece of the tender's text on one page, with its boxes there. */
export interface TextLine { d: string; p: number; t: string; boxes: Rect[]; q?: string; line?: number; endLine?: number }
/** The text a search reads. whole: every printed line of the tender, so a count of its pages is true. */
export interface Corpus { lines: TextLine[]; whole: boolean }

/** Every printed line of a run this browser keeps; a short line takes the next one as context. A file that did not
 * load (null) leaves the text short of whole. */
export function linesCorpus(b: ProjectBundle, files: Record<string, LinesFile | null>): Corpus {
  const lines: TextLine[] = []
  for (const d of b.docs) files[d.id]?.forEach((pg, pi) => pg.forEach((ln, li) => {
    const next = pg[li + 1]?.[4]
    const [x, y, w, h, t] = ln
    const left = Math.max(0, x - 0.6)
    lines.push({ d: d.id, p: pi + 1, t: t.length < 70 && next ? `${t} ${next}` : t, boxes: [[left, Math.max(0, y - 0.35), Math.min(100 - left, w + 1.2), h + 0.7]] })
  }))
  return { lines, whole: Object.values(files).every(Boolean) }
}

/** A private reading keeps the quotes of its final citations and no other text of the tender. */
export const quotesCorpus = (sources: Cited[]): Corpus => ({
  lines: [...new Map(sources.map((s) => [JSON.stringify([s.d, s.p, s.line, s.endLine, s.q]), s])).values()]
    .map((s) => ({ d: s.d, p: s.p, t: flat(s.q), boxes: s.boxes, q: s.q, line: s.line, endLine: s.endLine })),
  whole: false,
})

export type LineLink = 'post' | 'none'
export interface LineHit extends TextLine { cut: Cut; link: LineLink }
/** A question to the client or a risk, as Anbud lists them (lib/truth.ts anbudLists). */
export interface AskHit { sel: string; tag: string; glyph: GlyphKind; cut: Cut }
export interface Results {
  posts: { nr: string; cut: Cut }[]
  lines: LineHit[]
  asks: AskHit[]
  nLines: number
  pages: number
  linked: number
  whole: boolean
}

export function search(b: ProjectBundle, query: string, corpus: Corpus, maxLines = 40): Results {
  const q = normQ(query)
  const out: Results = { posts: [], lines: [], asks: [], nLines: 0, pages: 0, linked: 0, whole: corpus.whole }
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

  const idx = pageIndex(b)
  const seen = new Set<string>()
  for (const l of corpus.lines) {
    if (!has(l.t, q)) continue
    out.nLines++
    const key = pageKey(l.d, l.p)
    const link: LineLink = (idx.get(key) ?? []).some((x) => x.kind === 'p') ? 'post' : 'none'
    if (!seen.has(key)) { seen.add(key); out.pages++; if (link === 'post') out.linked++ }
    if (out.lines.length < maxLines) out.lines.push({ ...l, cut: cut(l.t, q), link })
  }
  return out
}

/** The grey line over the results. On the quotes of a private reading a count of pages would leave out every page
 * where the word stands uncited, so only "no hits" is said there. */
export function coverage(r: Results, query: string): string | null {
  if (!r.posts.length && !r.nLines && !r.asks.length) return 'Inga träffar. Prova ett annat ord.'
  if (!r.whole) return null
  if (!r.nLines) return 'Ingen träff i underlagets text.'
  const unlinked = r.pages - r.linked
  return `"${flat(query)}" finns på ${plural(r.pages, 'sida', 'sidor')} i underlaget. `
    + (unlinked ? `${fmtNum(r.linked)} av dem är kopplade till kalkylen. ${plural(unlinked, 'sida saknar', 'sidor saknar')} koppling.` : 'Alla är kopplade till kalkylen.')
}

const TRIES = ['laddplats', 'brandvarnare', 'håltagning', 'lokaler', 'garanti', 'golvvärme', 'tvättstuga', 'Ellevio', 'kabel', 'laddbox', 'jordfelsbrytare', 'stolp', 'moms', 'bidrag', 'Witty', 'LLM']
/** The words under Prova: the result's own, else the design's that find something in this result. */
export function suggestions(b: ProjectBundle, corpus: Corpus): string[] {
  if (b.search.suggest.length) return b.search.suggest
  return TRIES.filter((w) => { const r = search(b, w, corpus, 0); return r.posts.length + r.nLines + r.asks.length > 0 }).slice(0, 9)
}
