/**
 * A document's name in place of the reading's code for it. The reading calls each document of a tender D1, D2 ... and
 * writes that code in its prose, but a client who gets a question copied from Anbud has no "D4". The project context
 * puts the name in where a run this browser keeps enters the app, so every screen, the copy and the export read it. A
 * private reading comes named by the server, for its screens and both its files (api/review.py, named).
 */
import type { ProjectBundle } from '../types/bundle'

/** A word: a run of letters and digits, so "D1" is not a word of "D16", "AD1" or "D1a". */
const WORD = /[\p{L}\p{N}]+/gu

/** Replace document codes in prose only when none could be a code printed in the tender. */
export function documentNames(docs: { id: string; name: string }[], printed: Set<string>) {
  const names = new Map(docs.map((d) => [d.id, d.name]))
  return <S extends string | undefined>(s: S): S =>
    (!s || s.match(WORD)?.some((w) => printed.has(w)) ? s : s.replace(WORD, (w) => names.get(w) ?? w)) as S
}

/**
 * b with each document id of b that stands as a word in a prose field put as that document's name, the name the
 * "Källa:" line of a copied list uses. Only the fields shown, copied or exported change; refs, quotes and numbers do
 * not. A text that holds an id the tender's own page text (`tender`) also prints as a word stays as it is: there the
 * word may be the tender's, a door type "D4", not the reading's code.
 */
export function nameDocs(b: ProjectBundle, tender: string): ProjectBundle {
  const ids = new Set(b.docs.map((d) => d.id))
  const t = documentNames(b.docs, new Set([...tender.matchAll(WORD)].map((m) => m[0]).filter((w) => ids.has(w))))
  return {
    ...b,
    sections: b.sections.map((s) => ({ ...s, name: t(s.name), scope: t(s.scope) })),
    posts: b.posts.map((p) => ({
      ...p, name: t(p.name), basis: t(p.basis), ingar: t(p.ingar), note: t(p.note),
      estimate: p.estimate && { ...p.estimate, basis: t(p.estimate.basis) },
    })),
    flags: b.flags.map((f) => ({ ...f, title: t(f.title), desc: t(f.desc) })),
    krav: b.krav.map((k) => ({ ...k, text: t(k.text), why: t(k.why) })),
    checklist: b.checklist.map((c) => ({ ...c, label: t(c.label), note: t(c.note) })),
    tables: b.tables.map((x) => ({
      ...x, title: t(x.title), note: t(x.note), cols: x.cols.map((c) => ({ ...c, label: t(c.label) })),
      rows: x.rows.map((r) => ({ ...r, cells: Object.fromEntries(Object.entries(r.cells).map(([k, v]) => [k, typeof v === 'string' ? t(v) : v])) })),
    })),
    products: b.products.map((p) => ({
      ...p, name: t(p.name), data: t(p.data),
      ...(b.qualityReview && p.estimate && { estimate: { ...p.estimate, basis: t(p.estimate.basis) } }),
    })),
    overview: { ...b.overview, scopeIn: b.overview.scopeIn.map(t), scopeOut: b.overview.scopeOut.map(t) },
    docs: b.docs.map((d) => ({ ...d, pages: d.pages.map((pg) => ({ ...pg, summary: t(pg.summary) })) })),
  }
}
