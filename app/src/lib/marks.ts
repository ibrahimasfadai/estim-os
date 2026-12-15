/**
 * What code counts on a drawing for a line, from code's label index (b/labels.json, see pipeline/README.md): every
 * label the line's quantity quotes, on each sheet, with every place it is printed, and a place that two sheets of one
 * floor both print (b/overlaps.json) once. Code only compares identical strings;
 * which label a line counts is what the reading quoted. eval/scorecard.py counts by the same rules (drawing_counts).
 */
import type { Doc, Post, Rect, Ref } from '../types/bundle'

/** GET /api/projects/<id>/labels: for each page of A3 or larger, by doc and page, each short text run with a letter and
 * a digit but the rows of a legend, and every place it is printed, [x, y] in percent of the page. A page whose text is
 * drawn as curves has none. */
export type LabelIndex = Record<string, Record<string, Record<string, [number, number][]>>>

/** b/overlaps.json: by doc and page, each drawing page that shows one part of a floor with an earlier page, that page,
 * and the places here of the labels that stand on both, as the label index holds them. A result built before it has
 * none. */
export type Overlaps = Record<string, Record<string, { d: string; p: number; at: Record<string, [number, number][]> }>>

/** b/guides.json: the rows of the counts table, by id, taken from a drawing the tender calls a guide, and the posts, by
 * nr, that rest on them, each with the line where the tender says so. A result built before it has none. */
export interface Guides { counts: Record<string, Ref>; posts: Record<string, Ref[]> }
/** The id pipeline/check.py count_table gives the counts table, whose rows Guides.counts names. */
export const COUNTS = 'counts'

/** A drawing page that a line's quantity quotes, as its original when it is a copy, with the labels its quotes name
 * there. Without a label code has no count on the sheet; bare says the sheet prints no label at all. shared counts the
 * places left out here because they stand also on the earlier sheet d, p, which the line quotes too. */
export interface Sheet {
  d: string; p: number; labels: { label: string; at: [number, number][] }[]; bare: boolean
  shared?: { d: string; p: number; n: number }
}

/** The sheets of a line in the order it quotes them, and code's count over all of them: null when code has no count
 * on one of them. */
export interface DrawingCount { sheets: Sheet[]; code: number | null }

export const sheetSum = (s: Sheet) => s.labels.reduce((n, l) => n + l.at.length, 0)

/** Why code has no count on a sheet where no label is named. A sheet read from the picture (the manifest's `ocr`) can
 * keep labels from its text layer; only one without any is why its text is a picture. */
export const noCountWhy = (s: Sheet, picture: boolean) =>
  !s.bare ? 'citatet är inte en enda etikett' : picture ? 'bladets text är en bild' : 'bladet har inga etiketter som text'

/** null for a line whose quantity quotes no drawing page. A quote names a label when each of its words is that one
 * label of the page. A quote whose words are several labels of the page names those of them that another quote of the
 * line names alone. Where the line quotes two sheets that overlap and names a label on both, the later sheet leaves out
 * the places of it that stand on both. */
export function drawingCount(post: Post, index: LabelIndex, docs: Doc[], overlaps: Overlaps): DrawingCount | null {
  const sheets: Sheet[] = []
  const alone = new Set<string>()
  const several: [Sheet, Record<string, [number, number][]>, string[]][] = []
  const name = (s: Sheet, page: Record<string, [number, number][]>, w: string) => {
    if (!s.labels.some((l) => l.label === w)) s.labels.push({ label: w, at: page[w] })
  }
  for (const r of post.qtyRefs ?? []) {
    const dup = docs.find((x) => x.id === r.d)?.pages[r.p - 1]?.duplicateOf
    const [d, p] = dup ? [dup.d, dup.p] : [r.d, r.p]
    const page = index[d]?.[String(p)]
    if (!page) continue
    let s = sheets.find((x) => x.d === d && x.p === p)
    if (!s) sheets.push((s = { d, p, labels: [], bare: Object.keys(page).length === 0 }))
    const words = [...new Set((r.q ?? '').split(/\s+/).filter(Boolean))]
    if (!words.length || !words.every((w) => Object.hasOwn(page, w))) continue
    if (words.length === 1) { alone.add(words[0]); name(s, page, words[0]) } else several.push([s, page, words])
  }
  for (const [s, page, words] of several) for (const w of words) if (alone.has(w)) name(s, page, w)
  if (!sheets.length) return null
  for (const s of sheets) {
    const o = overlaps[s.d]?.[String(s.p)]
    const other = o && sheets.find((x) => x.d === o.d && x.p === o.p)
    if (!o || !other) continue
    let n = 0
    for (const l of s.labels) {
      if (!other.labels.some((x) => x.label === l.label)) continue
      const kept = [...l.at]
      for (const [a, b] of o.at[l.label] ?? []) {
        const i = kept.findIndex(([x, y]) => x === a && y === b)
        if (i >= 0) kept.splice(i, 1)
      }
      n += l.at.length - kept.length
      l.at = kept
    }
    if (n) s.shared = { d: o.d, p: o.p, n }
  }
  return { sheets, code: sheets.every((s) => s.labels.length) ? sheets.reduce((n, s) => n + sheetSum(s), 0) : null }
}

/** A ring around a label printed at [x, y], its top left in percent, on a page whose height is ar times its width: a
 * label of a few characters is far smaller than the ring. */
export function markRect(x: number, y: number, ar: number): Rect {
  const w = 1.2, h = w / ar
  return [x + 0.12 - w / 2, y + 0.1 - h / 2, w, h]
}
