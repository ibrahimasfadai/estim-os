/**
 * What code counts on a drawing for a line, from code's label index (b/labels.json, see pipeline/README.md): every
 * label the line's quantity quotes, on each sheet, with every place it is printed. Code only compares identical strings;
 * which label a line counts is what the reading quoted. eval/scorecard.py counts by the same rules (drawing_counts).
 */
import type { Doc, Post, Rect } from '../types/bundle'

/** GET /api/projects/<id>/labels: for each page of A3 or larger, by doc and page, each short text run with a letter and
 * a digit but the rows of a legend, and every place it is printed, [x, y] in percent of the page. A page whose text is
 * drawn as curves has none. */
export type LabelIndex = Record<string, Record<string, Record<string, [number, number][]>>>

/** A drawing page that a line's quantity quotes, as its original when it is a copy, with the labels its quotes name
 * there. Without a label code has no count on the sheet; bare says the sheet prints no label at all. */
export interface Sheet { d: string; p: number; labels: { label: string; at: [number, number][] }[]; bare: boolean }

/** The sheets of a line in the order it quotes them, and code's count over all of them: null when code has no count
 * on one of them. */
export interface DrawingCount { sheets: Sheet[]; code: number | null }

export const sheetSum = (s: Sheet) => s.labels.reduce((n, l) => n + l.at.length, 0)

/** null for a line whose quantity quotes no drawing page. A quote names a label when each of its words is that one
 * label of the page. */
export function drawingCount(post: Post, index: LabelIndex, docs: Doc[]): DrawingCount | null {
  const sheets: Sheet[] = []
  for (const r of post.qtyRefs ?? []) {
    const dup = docs.find((x) => x.id === r.d)?.pages[r.p - 1]?.duplicateOf
    const [d, p] = dup ? [dup.d, dup.p] : [r.d, r.p]
    const page = index[d]?.[String(p)]
    if (!page) continue
    let s = sheets.find((x) => x.d === d && x.p === p)
    if (!s) sheets.push((s = { d, p, labels: [], bare: Object.keys(page).length === 0 }))
    const words = new Set((r.q ?? '').split(/\s+/).filter(Boolean))
    const [w] = words
    if (words.size === 1 && Object.hasOwn(page, w) && !s.labels.some((l) => l.label === w)) s.labels.push({ label: w, at: page[w] })
  }
  if (!sheets.length) return null
  return { sheets, code: sheets.every((s) => s.labels.length) ? sheets.reduce((n, s) => n + sheetSum(s), 0) : null }
}

/** A ring around a label printed at [x, y], its top left in percent, on a page whose height is ar times its width: a
 * label of a few characters is far smaller than the ring. */
export function markRect(x: number, y: number, ar: number): Rect {
  const w = 1.2, h = w / ar
  return [x + 0.12 - w / 2, y + 0.1 - h / 2, w, h]
}
