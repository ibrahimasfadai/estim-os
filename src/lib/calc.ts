/**
 * Hours engine. Owner after phase 0: U2 (ports the prototype's calcFor exactly: formula, estimate,
 * level transitions, seriefaktor). This first version handles q*t, qFrom counts, overrides and % posts.
 */
import type { ProjectBundle, Post, Lvl } from '../types/bundle'
import type { CalcResult, PostCalc, Seg } from '../types/calc'
import type { ProjState } from '../state/store'

export const segOf = (lvl: string): Seg => (lvl === 'B' ? 'B' : lvl === 'R' ? 'R' : lvl === 'I' || lvl === 'SC' ? 'I' : lvl === 'SM' ? 'S' : 'A')

/** symCounts: code -> count per doc, from the sym files (qFrom). */
export function computeCalc(b: ProjectBundle, st: ProjState, symCounts: Record<string, Record<string, number>> = {}): CalcResult {
  const posts: Record<string, PostCalc> = {}
  const zero = (): Record<Seg, number> => ({ B: 0, R: 0, A: 0, I: 0, S: 0 })
  const secH = new Map<string, number>()
  const mont = st.settings['mont'] ?? b.crew.mont
  const one = (p: Post): PostCalc => {
    const ov = st.overrides[p.nr] ?? {}
    let q: number | null = p.q
    if (p.qFrom) { const c = symCounts[p.qFrom.doc]; if (c) q = p.qFrom.codes.reduce((a, k) => a + (c[k] ?? 0), 0) }
    if (q == null && p.estimate) q = p.estimate.q
    if (p.pctOf) {
      const fromSecs = (p.pctOf.secs ?? []).reduce((a, k) => a + (secH.get(k) ?? 0), 0)
      const fromPosts = (p.pctOf.posts ?? []).reduce((a, n) => a + (posts[n]?.h ?? 0), 0)
      q = Math.round((fromSecs + fromPosts) * 10) / 10
    }
    if (ov.q != null) q = ov.q
    const t = ov.t ?? p.t
    const overridden = ov.q != null || ov.t != null
    let lvl: PostCalc['lvl'] = p.lvl as Lvl
    if (overridden) lvl = p.lvl === 'SM' ? 'SC' : 'I'
    const inTotal = !p.outside && p.lvl !== 'EXT' && !(lvl === 'SM' && q == null)
    const h = q == null ? 0 : q * t
    return { nr: p.nr, q, t, h: inTotal ? h : 0, lvl, inTotal, overridden }
  }
  // non-% posts first, then % posts in bundle order (they may depend on earlier % posts)
  for (const p of b.posts) if (!p.pctOf) { const c = one(p); posts[p.nr] = c; if (c.inTotal) secH.set(p.sec, (secH.get(p.sec) ?? 0) + c.h) }
  for (const p of b.posts) if (p.pctOf) { const c = one(p); posts[p.nr] = c; if (c.inTotal) secH.set(p.sec, (secH.get(p.sec) ?? 0) + c.h) }
  const sections = b.sections.map((s) => {
    const ps = b.posts.filter((p) => p.sec === s.k)
    const seg = zero(); let h = 0
    for (const p of ps) { const c = posts[p.nr]; if (!c.inTotal) continue; seg[segOf(c.lvl)] += c.h; h += c.h }
    return { k: s.k, name: s.name, h, seg, posts: ps.map((p) => p.nr) }
  })
  const seg = zero(); let total = 0, outside = 0
  for (const s of sections) { total += s.h; (Object.keys(seg) as Seg[]).forEach((k) => (seg[k] += s.seg[k])) }
  for (const p of b.posts) if (p.outside) outside += (posts[p.nr].q ?? 0) * posts[p.nr].t
  const weeks = Math.round(total / (mont * b.crew.hoursPerWeek))
  return { posts, sections, total, seg, stated: seg.B + seg.R, outside, weeks, mont }
}
