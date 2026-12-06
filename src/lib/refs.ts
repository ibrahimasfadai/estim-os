/**
 * Resolve a verbatim quote to line boxes on a page. Shared by the Källpanel and scripts/validate.ts.
 * Matching ignores case, whitespace, soft hyphens and line-break hyphenation, and can span lines.
 */
import type { LinesFile, Rect, Ref } from '../types/bundle'

const norm = (s: string) => s.toLowerCase().replace(/­/g, '').replace(/[“”"']/g, '').replace(/[–—]/g, '-').replace(/\s+/g, '')

export function resolveQuote(lines: LinesFile, page: number, quote: string): Rect[] | null {
  const ls = lines[page - 1]
  if (!ls || !quote) return null
  const target = norm(quote)
  if (!target) return null
  // concatenate normalised line texts, remembering which line each char came from
  let acc = ''
  const owner: number[] = []
  ls.forEach((l, i) => {
    let t = norm(l[4])
    if (acc.endsWith('-') && t) { acc = acc.slice(0, -1); owner.pop() } // hyphenated line break
    for (let k = 0; k < t.length; k++) owner.push(i)
    acc += t
  })
  const at = acc.indexOf(target)
  if (at < 0) return null
  const used = new Set(owner.slice(at, at + target.length))
  return [...used].sort((a, b) => a - b).map((i) => { const [x, y, w, h] = ls[i]; return [x, y, w, h] as Rect })
}

export const refLabel = (r: Ref, short: (doc: string) => string) => r.label ?? `${short(r.d)} s. ${r.p}`
