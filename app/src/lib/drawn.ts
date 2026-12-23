/** How many of a post's things the drawings print, from the table 'drawing-counts' of a result (pipeline/drawings.py). A
 * row is one label of one post, with a ring for each place it is printed, or a sheet of the post that could not be
 * counted, with none. Nothing here changes a post. */
import type { ProjectBundle, Rect, Ref } from '../types/bundle'

export const DRAWN = 'drawing-counts'

/** What the drawings print for a post: how many, whether its button takes that number, the rings of each sheet with the
 * most first, and how many of each label. Null for a post without a count. */
export function drawn(b: ProjectBundle, nr: string) {
  const rows = b.tables.find((t) => t.id === DRAWN)?.rows.filter((x) => x.posts?.includes(nr)) ?? []
  if (!rows.length) return null
  const sheets: { at: Ref; rings: Rect[] }[] = []
  for (const { d, p, r = [] } of rows.flatMap((x) => x.refs ?? [])) {
    const sheet = sheets.find((s) => s.at.d === d && s.at.p === p)
    if (sheet) sheet.rings.push(...r)
    else sheets.push({ at: { d, p }, rings: [...r] })
  }
  return {
    n: sheets.reduce((n, s) => n + s.rings.length, 0), taken: rows.some((x) => x.lvl === 'R'),
    sheets: sheets.sort((a, z) => z.rings.length - a.rings.length),
    kinds: rows.filter((x) => x.cells.n).map((x) => [String(x.cells.what), Number(x.cells.n)] as const)
      .sort((a, z) => a[0].localeCompare(z[0], 'sv', { numeric: true })),
  }
}

/** The rings on a sheet: those of the post picked, and those of the other posts, so that a thing without a ring is one
 * that no post counts. Null when no post with a ring there is picked. */
export function ringsOn(b: ProjectBundle, sel: string | null, d: string, p: number): { own: Rect[]; rest: Rect[] } | null {
  const on = (nr: string) => drawn(b, nr)?.sheets.find((s) => s.at.d === d && s.at.p === p)?.rings ?? []
  const own = b.posts.filter((x) => `p:${x.nr}` === sel).flatMap((x) => on(x.nr))
  return own.length ? { own, rest: b.posts.filter((x) => `p:${x.nr}` !== sel).flatMap((x) => on(x.nr)) } : null
}
