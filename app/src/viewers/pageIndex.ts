/** Everything in the bundle that points at a page: posts, flags, krav, checks, rows, products. */
import { DRAWN, drawn } from '../lib/drawn'
import { distinct, quoted } from '../lib/refs'
import { anbudLists } from '../lib/truth'
import type { Doc, Manifest, ProjectBundle, Ref } from '../types/bundle'
import type { Review } from '../types/review'

export type ItemKind = 'p' | 'f' | 'k' | 'c' | 'row' | 'prod'
export interface PageItem { key: string; kind: ItemKind; tag: string; title: string; ref: Ref }
export type PageIndex = Map<string, PageItem[]>
/** The tag of a box that is not a post, a flag or a product whose code its quote prints. */
export const HIT = 'Träff'

const idx = new WeakMap<ProjectBundle, PageIndex>()
export const pageKey = (d: string, p: number) => `${d}|${p}`

export function pageIndex(b: ProjectBundle): PageIndex {
  const hit = idx.get(b)
  if (hit) return hit
  const m: PageIndex = new Map()
  const add = (key: string, kind: ItemKind, tag: string, title: string, refs: Ref[] | undefined) => {
    for (const ref of refs ?? []) {
      const k = pageKey(ref.d, ref.p)
      const arr = m.get(k) ?? []
      arr.push({ key, kind, tag, title, ref })
      m.set(k, arr)
    }
  }
  for (const p of b.posts) add(`p:${p.nr}`, 'p', p.nr, p.name, [...(p.qtyRefs ?? []), ...p.refs])
  for (const f of b.flags) add(`f:${f.id}`, 'f', '!', f.title, f.refs)
  for (const k of b.krav) add(`k:${k.id}`, 'k', HIT, k.text, k.refs)
  for (const c of b.checklist) add(`c:${c.id}`, 'c', HIT, c.label, c.refs)
  // a sheet that a post's things are counted on gave the post; the page draws the rings (ul-file.tsx)
  for (const p of b.posts) add(`p:${p.nr}`, 'p', p.nr, p.name, drawn(b, p.nr)?.sheets.filter((s) => s.rings.length).map((s) => s.at))
  for (const t of b.tables) if (t.id !== DRAWN) for (const r of t.rows) add(`row:${t.id}:${r.id}`, 'row', HIT, String(Object.values(r.cells)[0] ?? ''), r.refs)
  for (const p of b.products) add(`prod:${p.id}`, 'prod', quoted(p.code, p.refs) ? p.code : HIT, p.name, p.refs)
  idx.set(b, m)
  return m
}

/** Items on a page, one per selection key (first ref wins). */
export function itemsOn(b: ProjectBundle, d: string, p: number): PageItem[] {
  const all = pageIndex(b).get(pageKey(d, p)) ?? []
  const seen = new Set<string>()
  return all.filter((x) => (seen.has(x.key) ? false : (seen.add(x.key), true)))
}

/** What a page gave that Underlag and the Källpanel name: a post, a question or a risk, with its quotes on the page. A post
 * whose things are counted there can have none. */
export interface Thing { key: string; tag: string; name: string; kind: 'post' | 'fraga' | 'risk'; refs: Ref[] }

/** The posts, questions and risks that quote a page, and the posts whose things are counted on it. A question or a risk is
 * numbered as Frågor och risker numbers it. */
export function thingsOn(b: ProjectBundle, d: string, p: number): Thing[] {
  const on = (refs: Ref[]) => refs.filter((r) => r.d === d && r.p === p)
  const here = new Set(itemsOn(b, d, p).map((it) => it.key))
  const out: Thing[] = []
  for (const x of b.posts) {
    const refs = on(distinct([...(x.qtyRefs ?? []), ...x.refs]))
    if (here.has(`p:${x.nr}`)) out.push({ key: `p:${x.nr}`, tag: x.nr, name: x.name, kind: 'post', refs })
  }
  const lists = anbudLists(b)
  lists.fragor.forEach((it) => { const refs = on(it.refs); if (refs.length) out.push({ key: it.sel, tag: `F${it.n}`, name: it.title, kind: 'fraga', refs }) })
  lists.forbehall.forEach((it) => { const refs = on(it.refs); if (refs.length) out.push({ key: it.sel, tag: `R${it.n}`, name: it.title, kind: 'risk', refs }) })
  return out
}

/** How the picked item's own sources on a page are tagged and named: as the page lists the item, else as a hit. */
export function hitOn(b: ProjectBundle, d: string, p: number, sel: string | null): { tag: string; label: string } {
  const own = itemsOn(b, d, p).find((it) => it.key === sel)
  const tag = own?.tag ?? HIT
  return { tag, label: !own || tag === HIT ? 'Sökträff' : own.kind === 'f' ? 'Flagga' : own.title }
}

/** Posts that point at a doc (refs or qtyRefs). */
export function postsOnDoc(b: ProjectBundle, d: string): string[] {
  const out = new Set<string>()
  for (const p of b.posts) if ([...(p.qtyRefs ?? []), ...p.refs].some((r) => r.d === d)) out.add(p.nr)
  return [...out]
}

/** The pages of a document that a private reading keeps, its cited pages in order (api/review.py). Null where every page is kept. */
export const keptPages = (review: Pick<Review, 'sources'> | null, d: string): number[] | null =>
  review ? [...new Set(review.sources.filter((s) => s.d === d).map((s) => s.p))].sort((a, z) => a - z) : null

/** The page next to p in a direction, among the kept pages of a document of n pages, or null at its end. */
export function stepPage(kept: number[] | null, n: number, p: number, dir: -1 | 1): number | null {
  if (!kept) return p + dir >= 1 && p + dir <= n ? p + dir : null
  return (dir > 0 ? kept.find((x) => x > p) : kept.findLast((x) => x < p)) ?? null
}

/** A sheet of drawings: a page wider than it is tall. */
export const onDrawing = (doc: Pick<Doc, 'id'>, m: Manifest, p: number) => (m.docs[doc.id]?.ar?.[p - 1] ?? 1.414) < 1
