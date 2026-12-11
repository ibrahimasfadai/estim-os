/**
 * Resolve a verbatim quote to line boxes on a page. Shared by the Källpanel and scripts/validate.ts.
 * Matching ignores case, whitespace, soft hyphens and line-break hyphenation, and can span lines.
 * Boxes are trimmed to the quoted part of the first and last line (proportional to characters).
 */
import type { LinesFile, Rect, Ref } from '../types/bundle'

const norm = (s: string) => s.toLowerCase().replace(/­/g, '').replace(/[“”"'‘’]/g, '').replace(/[–—]/g, '-').replace(/\s+/g, '')

interface Acc { text: string; owner: number[]; pos: number[] }

function build(ls: LinesFile[number], joinHyphen: boolean): Acc {
  let text = ''
  const owner: number[] = []
  const pos: number[] = []
  ls.forEach((l, i) => {
    const t = norm(l[4])
    if (joinHyphen && text.endsWith('-') && t) { text = text.slice(0, -1); owner.pop(); pos.pop() } // hyphenated line break
    for (let k = 0; k < t.length; k++) { owner.push(i); pos.push(k) }
    text += t
  })
  return { text, owner, pos }
}

export function resolveQuote(lines: LinesFile, page: number, quote: string): Rect[] | null {
  const ls = lines[page - 1]
  if (!ls || !quote) return null
  const target = norm(quote)
  if (!target) return null
  for (const joinHyphen of [true, false]) {
    const acc = build(ls, joinHyphen)
    const at = acc.text.indexOf(target)
    if (at < 0) continue
    const span = new Map<number, [number, number]>() // line -> [first char, last char] in the match
    for (let k = at; k < at + target.length; k++) {
      const i = acc.owner[k], c = acc.pos[k]
      const s = span.get(i)
      if (!s) span.set(i, [c, c]); else s[1] = c
    }
    return [...span.entries()].sort((a, b) => a[0] - b[0]).map(([i, [c0, c1]]) => {
      const [x, y, w, h, t] = ls[i]
      const len = norm(t).length || 1
      if (c0 === 0 && c1 >= len - 1) return [x, y, w, h] as Rect
      const pad = 1.2 / len // a little air for proportional fonts
      const a = Math.max(0, c0 / len - pad), b = Math.min(1, (c1 + 1) / len + pad)
      return [x + w * a, y, Math.max(w * (b - a), Math.min(w, 1.2)), h] as Rect
    })
  }
  return null
}

/** A quote of refs prints text, by the matching of resolveQuote. */
export const quoted = (text: string, refs: Ref[]) => !!norm(text) && refs.some((r) => !!r.q && norm(r.q).includes(norm(text)))

/** Chip text: the ref's own label, else "E-BSK s. 13". Pass pages to drop "s. 1" on single-page docs (drawings). */
export const refLabel = (r: Ref, short: (doc: string) => string, pages?: (doc: string) => number) =>
  r.label ?? (pages && pages(r.d) === 1 ? short(r.d) : `${short(r.d)} s. ${r.p}`)

/** Stable identity of a ref, for "is this chip the one shown". */
export const refKey = (r: Ref | null | undefined) =>
  r ? [r.d, r.p, r.q ?? '', (r.sym?.codes ?? []).join('+'), r.sym?.preset ?? '', (r.rows ?? []).join('+'), (r.r ?? []).map((x) => x.join(',')).join(';')].join('|') : ''

export const sameRef = (a: Ref | null | undefined, b: Ref | null | undefined) => !!a && !!b && refKey(a) === refKey(b)

/** Each source once, in order. */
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

/** Union of rects (percent space). */
export function unionRect(rs: Rect[]): Rect | null {
  if (!rs.length) return null
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity
  for (const [x, y, w, h] of rs) { x0 = Math.min(x0, x); y0 = Math.min(y0, y); x1 = Math.max(x1, x + w); y1 = Math.max(y1, y + h) }
  return [x0, y0, x1 - x0, y1 - y0]
}
