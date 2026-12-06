/** Search over one project: posts, questions, risks, flags and the documents' text layer. Pure functions. */
import type { LinesFile, ProjectBundle, Rect } from '../types/bundle'
import { pageIndex, pageKey } from '../viewers/pageIndex'

export const normQ = (s: string) => s.toLocaleLowerCase('sv').replace(/\s+/g, ' ').trim()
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

export type LineLink = 'post' | 'other' | 'none'
export interface LineHit { d: string; p: number; box: Rect; cut: Cut; link: LineLink }
export interface QrHit { kind: 'q' | 'r' | 'f'; id: string; tag: string; text: string; cut: Cut }
export interface Results {
  posts: { nr: string; cut: Cut }[]
  lines: LineHit[]
  qr: QrHit[]
  nLines: number
  pages: number
  linked: number
}

export function search(b: ProjectBundle, query: string, lines: Record<string, LinesFile>, maxLines = 40): Results {
  const q = normQ(query)
  const out: Results = { posts: [], lines: [], qr: [], nLines: 0, pages: 0, linked: 0 }
  if (q.length < 2) return out
  for (const p of b.posts) {
    const hay = [p.nr, p.name, p.note, p.basis, p.ingar, p.norm?.label, p.norm?.code].filter(Boolean).join(' · ')
    if (has(hay, q) && out.posts.length < 6) out.posts.push({ nr: p.nr, cut: cut(has(p.name, q) ? p.name : hay, q) })
  }
  for (const x of b.questions) { const t = `${x.text} ${x.why}`; if (has(t, q)) out.qr.push({ kind: 'q', id: x.id, tag: `Fråga ${x.n}`, text: x.text, cut: cut(has(x.text, q) ? x.text : t, q) }) }
  b.risks.forEach((x) => { const t = `${x.title} ${x.desc}`; if (has(t, q)) out.qr.push({ kind: 'r', id: x.id, tag: 'Risk', text: x.title, cut: cut(has(x.title, q) ? x.title : t, q) }) })
  for (const x of b.flags) { const t = `${x.title} ${x.desc}`; if (has(t, q)) out.qr.push({ kind: 'f', id: x.id, tag: x.kind === 'saknas' ? 'Saknas' : x.kind === 'motstrid' ? 'Går isär' : 'Notering', text: x.title, cut: cut(has(x.title, q) ? x.title : t, q) }) }
  out.qr = out.qr.slice(0, 6)

  const idx = pageIndex(b)
  const seen = new Set<string>()
  for (const d of b.docs) {
    const lf = lines[d.id]
    if (!lf) continue
    lf.forEach((pg, pi) => pg.forEach((ln, li) => {
      if (!has(ln[4], q)) return
      out.nLines++
      const key = pageKey(d.id, pi + 1)
      const items = idx.get(key) ?? []
      const link: LineLink = items.some((x) => x.kind === 'p') ? 'post' : items.length ? 'other' : 'none'
      if (!seen.has(key)) { seen.add(key); out.pages++; if (link !== 'none') out.linked++ }
      if (out.lines.length >= maxLines) return
      // short lines get the next line as context
      const next = pg[li + 1]?.[4]
      const text = ln[4].length < 70 && next ? `${ln[4]} ${next}` : ln[4]
      const [x, y, w, h] = ln
      const box: Rect = [Math.max(0, x - 0.6), Math.max(0, y - 0.35), Math.min(100 - Math.max(0, x - 0.6), w + 1.2), h + 0.7]
      out.lines.push({ d: d.id, p: pi + 1, box, cut: cut(text, q), link })
    }))
  }
  return out
}
