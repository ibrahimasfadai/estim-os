/**
 * Resolve a verbatim quote to line boxes on a page. Shared by the Källpanel and scripts/validate.ts.
 * Matching ignores case, whitespace, soft hyphens and line-break hyphenation, and can span lines.
 * Boxes are trimmed to the quoted part of the first and last line (proportional to characters).
 */
import type { LinesFile, Rect, Ref } from '../types/bundle'

const norm = (s: string) => s.toLowerCase().replace(/­/g, '').replace(/[“”"'‘’]/g, '').replace(/[–—]/g, '-').replace(/\s+/g, '')

interface Acc { text: string; owner: number[]; pos: number[]; numbers: Set<number>; single: Set<number> }

// Decimal blocks added after Unicode 15, as in check.py. An older browser can still locate their boundaries.
const recentDigits = /[\u{10D40}-\u{10D49}\u{116D0}-\u{116E3}\u{11BF0}-\u{11BF9}\u{11DE0}-\u{11DE9}\u{16130}-\u{16139}\u{16D70}-\u{16D79}\u{1CCF0}-\u{1CCF9}\u{1E5F1}-\u{1E5FA}]/gu

/** Match complete Unicode numbers before removing spaces. Offsets here are for String.indexOf only. */
function insideNumbers(raw: string, offset = 0, numbers = new Set<number>()) {
  const pattern = /(?:(?<![\p{L}\p{N}_])\p{Nd}{1,3}(?:[ \u00a0\u1680\u2000-\u200a\u202f\u205f\u3000\ufeff]+\p{Nd}{3}(?!\p{Nd}))+|\p{Nd}+)(?:\n?[.,]\n?\p{Nd}+)*/gu
  // Use a decimal of the same UTF-16 width for the boundary scan only. Search the untouched digits in occurrence.
  raw = raw.replace(/­/g, '').replace(recentDigits, '𝟘')
  let previous = 0
  for (const token of raw.matchAll(pattern)) {
    offset += norm(raw.slice(previous, token.index)).length
    const end = offset + norm(token[0]).length
    for (let k = offset + 1; k < end; k++) numbers.add(k)
    previous = token.index + token[0].length
    offset = end
  }
  return numbers
}

function build(ls: LinesFile[number], joinHyphen: boolean, anchored: boolean): Acc {
  let text = ''
  const owner: number[] = []
  const pos: number[] = []
  const numbers = new Set<number>()
  const single = new Set<number>()
  ls.forEach((l, i) => {
    const t = norm(l[4])
    // On numbered lines only join a broken word. A range like 12- / 14 must keep its dash.
    if (joinHyphen && text.endsWith('-') && t && (!anchored || (/\p{L}-$/u.test(text) && /^\p{L}/u.test(t)))) {
      text = text.slice(0, -1); owner.pop(); pos.pop()
    }
    if (anchored) {
      // Include a neighbouring code point so a decimal separator can sit on either side of a box boundary.
      const left = i ? [...ls[i - 1][4]].at(-1) ?? '' : ''
      const right = i + 1 < ls.length ? [...ls[i + 1][4]][0] ?? '' : ''
      insideNumbers([left, l[4], right].join('\n'), text.length - norm(left).length, numbers)
      if ([...t].length === 1) single.add(i)
      // Both UTF-16 halves of an astral character belong to one printed position, as in Python.
      let c = 0
      for (const char of t) {
        for (let j = 0; j < char.length; j++) { owner.push(i); pos.push(c) }
        c++
      }
    } else {
      for (let k = 0; k < t.length; k++) { owner.push(i); pos.push(k) }
    }
    text += t
  })
  return { text, owner, pos, numbers, single }
}

/** First legacy match, or the unique match spanning both ends of a numbered range. Mirrors check.py. */
function occurrence({ text, owner, numbers, single }: Acc, target: string, last: number, expected?: Set<number>) {
  let at = text.indexOf(target)
  if (!expected) return at
  let found = -1
  while (at >= 0 && owner[at] === 0) {
    const end = at + target.length
    let matches = owner[end - 1] === last && !numbers.has(at) && !numbers.has(end)
    for (let i = at + 1; matches && i < end; i++) {
      // Allow digits drawn one per box, but never combine "Rum 1" and "4 st" into "14 st".
      matches = numbers.has(i) === expected.has(i - at) ||
        (owner[i] !== owner[i - 1] && single.has(owner[i]) && single.has(owner[i - 1]))
    }
    if (matches) {
      if (found >= 0) return -1
      found = at
    }
    at = text.indexOf(target, at + 1)
  }
  return found
}

export function resolveQuote(lines: LinesFile, page: number, quote: string, line?: number, endLine?: number): Rect[] | null {
  let ls = lines[page - 1]
  if (!Number.isInteger(page) || !ls || !quote) return null
  const anchored = line !== undefined || endLine !== undefined
  if (anchored) {
    if (line == null || endLine == null || !Number.isInteger(line) || !Number.isInteger(endLine) ||
        line < 1 || line > endLine || endLine > ls.length) return null
    ls = ls.slice(line - 1, endLine)
  }
  const target = norm(quote)
  if (!target) return null
  const expected = anchored ? insideNumbers(quote) : undefined
  for (const joinHyphen of [true, false]) {
    const acc = build(ls, joinHyphen, anchored)
    const at = occurrence(acc, target, ls.length - 1, expected)
    if (at < 0) continue
    const span = new Map<number, [number, number]>() // line -> [first char, last char] in the match
    for (let k = at; k < at + target.length; k++) {
      const i = acc.owner[k], c = acc.pos[k]
      const s = span.get(i)
      if (!s) span.set(i, [c, c]); else s[1] = c
    }
    return [...span.entries()].sort((a, b) => a[0] - b[0]).map(([i, [c0, c1]]) => {
      const [x, y, w, h, t] = ls[i]
      const len = (anchored ? [...norm(t)].length : norm(t).length) || 1
      if (c0 === 0 && c1 >= len - 1) return [x, y, w, h] as Rect
      const pad = 1.2 / len // a little air for proportional fonts
      const a = Math.max(0, c0 / len - pad), b = Math.min(1, (c1 + 1) / len + pad)
      return [x + w * a, y, Math.max(w * (b - a), Math.min(w, 1.2)), h] as Rect
    })
  }
  return null
}

/** A quote of refs prints text, by the matching of resolveQuote, from the start of a word to the end of one: a code
 * the reading made by shortening a word, "BRANDTÄTN" of "brandtätning", is not printed. */
export function quoted(text: string, refs: Ref[]) {
  const target = norm(text)
  return !!target && refs.some((r) => {
    let all = ''
    const edges = new Set([0])
    for (const piece of r.q?.replace(/­/g, '').match(/[\p{L}\p{N}]+|[^\p{L}\p{N}]+/gu) ?? []) edges.add((all += norm(piece)).length)
    for (let at = all.indexOf(target); at >= 0; at = all.indexOf(target, at + 1)) if (edges.has(at) && edges.has(at + target.length)) return true
    return false
  })
}

/** Chip text: the ref's own label, else "E-BSK s. 13". Pass pages to drop "s. 1" on single-page docs (drawings). */
export const refLabel = (r: Ref, short: (doc: string) => string, pages?: (doc: string) => number) =>
  r.label ?? (pages && pages(r.d) === 1 ? short(r.d) : `${short(r.d)} s. ${r.p}`)

/** Stable identity of a ref, for "is this chip the one shown". */
export const refKey = (r: Ref | null | undefined) =>
  r ? [r.d, r.p, r.line, r.endLine, r.q ?? '', (r.sym?.codes ?? []).join('+'), r.sym?.preset ?? '', (r.rows ?? []).join('+'), (r.r ?? []).map((x) => x.join(',')).join(';')].join('|') : ''

export const sameRef = (a: Ref | null | undefined, b: Ref | null | undefined) => !!a && !!b && refKey(a) === refKey(b)

/** Where a source shows: its page, and on a drawing or a list the symbols or rows it lights. */
const placeKey = (r: Ref) => [r.d, r.p, (r.sym?.codes ?? []).join('+'), r.sym?.preset ?? '', (r.rows ?? []).join('+')].join('|')
export const samePlace = (a: Ref | null | undefined, b: Ref | null | undefined) => !!a && !!b && placeKey(a) === placeKey(b)

/** Each page once, by its first source, in order: a chip and a step of the viewer each. */
export const distinctPlaces = (refs: Ref[]) => refs.filter((r, i) => refs.findIndex((x) => samePlace(x, r)) === i)

/** Each source once, in order. */
/** A source's rects on page `p`: its own, else its quote found in the page's lines. */
export const refRects = (r: Ref, p: number, lines: LinesFile | null | undefined): Rect[] =>
  r.r ?? (r.q && lines ? resolveQuote(lines, p, r.q, r.line, r.endLine) ?? [] : [])
export const distinct = (refs: Ref[]) => refs.filter((r, i) => refs.findIndex((x) => sameRef(x, r)) === i)

/** The chip name of each source of one line, by refKey. Sources that would share a name are numbered in order,
 * "Beskr. s. 5 · 1" and "Beskr. s. 5 · 2", so no two sources of the line have the same name. */
export function chipNames(refs: Ref[], name: (r: Ref) => string): Map<string, string> {
  const base = new Map(distinct(refs).map((r) => [refKey(r), name(r)]))
  const total = new Map<string, number>()
  for (const n of base.values()) total.set(n, (total.get(n) ?? 0) + 1)
  const seen = new Map<string, number>()
  return new Map([...base].map(([k, n]) => {
    if (total.get(n) === 1) return [k, n]
    const i = (seen.get(n) ?? 0) + 1
    seen.set(n, i)
    return [k, `${n} · ${i}`]
  }))
}
