/**
 * The figures the screens show, from the ones the server calculated (api/review.py, calculate): each post's quantity,
 * its hours and whether they count, the section sums and level segments, the posts outside the total, and the weeks a
 * crew takes on site hours. Nothing here produces money amounts.
 */
import type { ProjectBundle } from '../types/bundle'
import type { CalcResult, PostCalc, Seg } from '../types/calc'
import type { Review } from '../types/review'

export const segOf = (lvl: string): Seg => (lvl === 'B' ? 'B' : lvl === 'R' ? 'R' : lvl === 'I' || lvl === 'SC' ? 'I' : lvl === 'SM' ? 'S' : 'A')
const zero = (): Record<Seg, number> => ({ B: 0, R: 0, A: 0, I: 0, S: 0 })

/** Sections whose hours are not site work (projektering), left out of the weeks estimate. */
function offsiteSections(b: ProjectBundle): string[] {
  return b.sections.filter((s) => /^(off|offsite|projektering)$/i.test(s.group ?? '') || /^projektering/i.test(s.name)).map((s) => s.k)
}

export function reviewCalc(b: ProjectBundle, review: Review): CalcResult {
  const posts: Record<string, PostCalc> = {}
  for (const r of review.posts) {
    const counted = r.included && (r.corrected || (r.lvl !== 'SP' && r.lvl !== 'SM')) && r.q != null
    posts[r.nr] = {
      nr: r.nr, q: r.q, t: r.t, h: counted ? r.h : 0, lvl: r.corrected ? (r.lvl === 'SM' ? 'SC' : 'I') : r.lvl,
      inTotal: counted, overridden: r.corrected, hRaw: (r.q ?? 0) * r.t,
    }
  }
  const sections = b.sections.map((s) => {
    const ps = b.posts.filter((p) => p.sec === s.k)
    const seg = zero(); let h = 0
    for (const p of ps) { const c = posts[p.nr]; if (!c.inTotal) continue; seg[segOf(c.lvl)] += c.h; h += c.h }
    return { k: s.k, name: s.name, h, seg, posts: ps.map((p) => p.nr) }
  })
  const seg = zero(); let sum = 0, outside = 0
  for (const s of sections) { sum += s.h; (Object.keys(seg) as Seg[]).forEach((k) => (seg[k] += s.seg[k])) }
  const options = b.posts.filter((p) => p.outside || !p.unit).map((p) => p.nr)
  for (const nr of options) outside += posts[nr].hRaw
  const settings = Object.fromEntries(b.settings.flatMap((g) => g.items).map((it) => [it.id, it.value]))
  const offsite = offsiteSections(b)
  return {
    posts, sections, total: review.hours, seg, outside, options,
    siteHours: sum - sections.filter((s) => offsite.includes(s.k)).reduce((a, s) => a + s.h, 0),
    mont: Math.max(1, Math.round(settings['mont'] ?? b.crew.mont)),
    hoursPerWeek: settings['hoursPerWeek'] ?? settings['hpw'] ?? b.crew.hoursPerWeek,
  }
}

/** The weeks a crew of this size takes on the site hours. */
export const weeksFor = (c: CalcResult, mont: number) => (c.siteHours > 0 ? Math.max(1, Math.round(c.siteHours / (Math.max(1, mont) * c.hoursPerWeek))) : 0)
