/** Everything in the bundle that points at a page: posts, questions, risks, terms, flags, krav, checks, rows, products. */
import type { ProjectBundle, Ref } from '../types/bundle'

export type ItemKind = 'p' | 'q' | 'r' | 't' | 'f' | 'k' | 'c' | 'row' | 'prod'
export interface PageItem { key: string; kind: ItemKind; tag: string; title: string; ref: Ref }
export type PageIndex = Map<string, PageItem[]>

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
  for (const q of b.questions) add(`q:${q.id}`, 'q', `F${q.n}`, q.text, q.refs)
  b.risks.forEach((r, i) => add(`r:${r.id}`, 'r', `R${i + 1}`, r.title, r.refs))
  for (const t of b.terms) add(`t:${t.id}`, 't', 'AF', t.title, [t.ref])
  for (const f of b.flags) add(`f:${f.id}`, 'f', '!', f.title, f.refs)
  for (const k of b.krav) add(`k:${k.id}`, 'k', 'K', k.text, k.refs)
  for (const c of b.checklist) add(`c:${c.id}`, 'c', '·', c.label, c.refs)
  for (const t of b.tables) for (const r of t.rows) add(`row:${t.id}:${r.id}`, 'row', '#', String(Object.values(r.cells)[0] ?? r.id), r.refs)
  for (const p of b.products) add(`prod:${p.id}`, 'prod', p.code, p.name, p.refs)
  idx.set(b, m)
  return m
}

/** Items on a page, one per selection key (first ref wins). */
export function itemsOn(b: ProjectBundle, d: string, p: number): PageItem[] {
  const all = pageIndex(b).get(pageKey(d, p)) ?? []
  const seen = new Set<string>()
  return all.filter((x) => (seen.has(x.key) ? false : (seen.add(x.key), true)))
}

/** Posts that point at a doc (refs or qtyRefs). */
export function postsOnDoc(b: ProjectBundle, d: string): string[] {
  const out = new Set<string>()
  for (const p of b.posts) if ([...(p.qtyRefs ?? []), ...p.refs].some((r) => r.d === d) || p.qFrom?.doc === d) out.add(p.nr)
  return [...out]
}

export const KIND_LABEL: Record<ItemKind, string> = { p: 'Post', q: 'Fråga', r: 'Risk', t: 'Villkor i AF', f: 'Notering', k: 'Krav', c: 'Poster utan ritning', row: 'Rad', prod: 'Produkt' }
