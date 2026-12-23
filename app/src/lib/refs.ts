import type { Ref } from '../types/bundle'

const norm = (s: string) => s.toLowerCase().replace(/­/g, '').replace(/[“”"'‘’]/g, '').replace(/[–—]/g, '-').replace(/\s+/g, '')

/** A quote of refs prints text, whatever its case, spaces and kind of dash, from the start of a word to the end of
 * one: a code the reading made by shortening a word, "BRANDTÄTN" of "brandtätning", is not printed. */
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
  r ? [r.d, r.p, r.line, r.endLine, r.q ?? '', (r.r ?? []).map((x) => x.join(',')).join(';')].join('|') : ''

export const sameRef = (a: Ref | null | undefined, b: Ref | null | undefined) => !!a && !!b && refKey(a) === refKey(b)

/** Whether two sources show on the same page. */
export const samePlace = (a: Ref | null | undefined, b: Ref | null | undefined) => !!a && !!b && a.d === b.d && a.p === b.p

/** Each page once, by its first source, in order: a chip and a step of the viewer each. */
export const distinctPlaces = (refs: Ref[]) => refs.filter((r, i) => refs.findIndex((x) => samePlace(x, r)) === i)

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
