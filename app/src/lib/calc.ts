/**
 * Hours engine. Owner: U2. Port of calcFor in Main.dc.html (1770–1824), hours only:
 *  - quantity precedence: override > formula > qFrom (symbol boxes) > estimate > q
 *  - level transitions: the level says where the quantity comes from, or for a % post the rate. When the estimator
 *    sets it, SM becomes SC and everything else I; a time per unit alone leaves the level. An accepted Förslag (SP)
 *    becomes I
 *  - SM without a quantity set by the estimator, EXT and outside/option posts never count in the total
 *  - % posts (pctOf) are computed after all other posts, in bundle order, so a % post can build on
 *    earlier % posts (arbetsledning on top of the tillägg)
 *  - section sums and level segments; weeks from the crew setting on site hours
 * Nothing here produces money amounts.
 */
import type { ProjectBundle, Post, RuntimeLvl } from '../types/bundle'
import type { CalcResult, PostCalc, QtySource, Seg } from '../types/calc'
import type { ProjState } from '../state/store'
import type { Review } from '../types/review'

export const segOf = (lvl: string): Seg => (lvl === 'B' ? 'B' : lvl === 'R' ? 'R' : lvl === 'I' || lvl === 'SC' ? 'I' : lvl === 'SM' ? 'S' : 'A')
const zero = (): Record<Seg, number> => ({ B: 0, R: 0, A: 0, I: 0, S: 0 })

// ---------------------------------------------------------------- formula evaluator
/** Evaluate a small arithmetic expression: numbers (1.5 or 1,5), identifiers, + - * / × ÷ ( ),
 * and the functions round(x[, dec]), ceil, floor, min, max. Returns null on any error or unknown name. */
export function evalExpr(expr: string, lookup: (id: string) => number | undefined): number | null {
  const toks: (string | number)[] = []
  const s = expr.replace(/×/g, '*').replace(/÷/g, '/').replace(/−/g, '-')
  let i = 0
  while (i < s.length) {
    const c = s[i]
    if (/\s/.test(c)) { i++; continue }
    const num = /^\d+(?:[.,]\d+)?/.exec(s.slice(i))
    if (num) { toks.push(Number(num[0].replace(',', '.'))); i += num[0].length; continue }
    const id = /^[A-Za-z_åäöÅÄÖ][\wåäöÅÄÖ.]*/.exec(s.slice(i))
    if (id) { toks.push('$' + id[0]); i += id[0].length; continue }
    if ('+-*/(),;'.includes(c)) { toks.push(c === ';' ? ',' : c); i++; continue }
    return null
  }
  let p = 0
  const peek = () => toks[p]
  const fail = (): never => { throw new Error('expr') }
  const FN: Record<string, (a: number[]) => number> = {
    round: (a) => { const d = a[1] ?? 0; const f = 10 ** d; return Math.round(a[0] * f) / f },
    ceil: (a) => Math.ceil(a[0]), floor: (a) => Math.floor(a[0]),
    min: (a) => Math.min(...a), max: (a) => Math.max(...a),
  }
  const primary = (): number => {
    const t = toks[p++]
    if (typeof t === 'number') return t
    if (t === '(') { const v = sum(); if (toks[p++] !== ')') fail(); return v }
    if (t === '-') return -primary()
    if (t === '+') return primary()
    if (typeof t === 'string' && t.startsWith('$')) {
      const name = t.slice(1)
      if (peek() === '(' && FN[name.toLowerCase()]) {
        p++
        const args: number[] = []
        if (peek() !== ')') { args.push(sum()); while (peek() === ',') { p++; args.push(sum()) } }
        if (toks[p++] !== ')') fail()
        return FN[name.toLowerCase()](args)
      }
      const v = lookup(name)
      if (v == null || !Number.isFinite(v)) fail()
      return v as number
    }
    return fail()
  }
  const prod = (): number => {
    let v = primary()
    while (peek() === '*' || peek() === '/') { const op = toks[p++]; const r = primary(); v = op === '*' ? v * r : v / r }
    return v
  }
  const sum = (): number => {
    let v = prod()
    while (peek() === '+' || peek() === '-') { const op = toks[p++]; const r = prod(); v = op === '+' ? v + r : v - r }
    return v
  }
  try {
    if (!toks.length) return null
    const v = sum()
    if (p !== toks.length || !Number.isFinite(v)) return null
    return v
  } catch { return null }
}

// ---------------------------------------------------------------- settings
/** Effective setting values: bundle defaults, then what the estimator changed. */
export function settingValues(b: ProjectBundle, st: Pick<ProjState, 'settings'>): Record<string, number> {
  const out: Record<string, number> = {}
  for (const g of b.settings) for (const it of g.items) out[it.id] = it.value
  for (const [k, v] of Object.entries(st.settings ?? {})) if (typeof v === 'number' && Number.isFinite(v)) out[k] = v
  return out
}

/** Sections whose hours are not site work (projektering), left out of the weeks estimate. */
export function offsiteSections(b: ProjectBundle): string[] {
  return b.sections.filter((s) => /^(off|offsite|projektering)$/i.test(s.group ?? '') || /^projektering/i.test(s.name)).map((s) => s.k)
}

// ---------------------------------------------------------------- calc
/** symCounts: code -> count per doc, from the sym files (qFrom). */
export function computeCalc(b: ProjectBundle, st: ProjState, symCounts: Record<string, Record<string, number>> = {}): CalcResult {
  const posts: Record<string, PostCalc> = {}
  const secH = new Map<string, number>()
  const settings = settingValues(b, st)
  const overrides = st.overrides ?? {}
  const accepted = st.accepted ?? {}

  // names a formula may use: settings, the project KPI, symbol codes (summed over sheets), q_<nr>
  const symTotal: Record<string, number> = {}
  for (const c of Object.values(symCounts)) for (const [k, v] of Object.entries(c)) symTotal[k] = (symTotal[k] ?? 0) + v
  const lookup = (id: string): number | undefined => {
    if (id in settings) return settings[id]
    if (id === 'kpi') return b.meta.kpi.count
    if (/^q_/.test(id)) { const nr = id.slice(2).replace(/_/g, '.'); return posts[nr]?.q ?? undefined }
    if (id in symTotal) return symTotal[id]
    return undefined
  }

  const one = (p: Post): PostCalc => {
    const ov = overrides[p.nr] ?? {}
    const qOv = typeof ov.q === 'number' && Number.isFinite(ov.q)
    const tOv = typeof ov.t === 'number' && Number.isFinite(ov.t)
    let q: number | null = null
    let qSrc: QtySource = 'none'
    let base: number | undefined
    let formulaQ: number | null | undefined

    if (p.pctOf) {
      const fromSecs = (p.pctOf.secs ?? []).reduce((a, k) => a + (secH.get(k) ?? 0), 0)
      const fromPosts = (p.pctOf.posts ?? []).reduce((a, n) => a + (posts[n]?.h ?? 0), 0)
      base = fromSecs + fromPosts
      q = base; qSrc = 'pct'
    } else {
      if (p.formula) formulaQ = evalExpr(p.formula.expr, lookup)
      let fromSym: number | null = null
      if (p.qFrom) {
        const c = symCounts[p.qFrom.doc]
        if (c) fromSym = p.qFrom.codes.reduce((a, k) => a + (c[k] ?? 0), 0)
      }
      if (formulaQ != null) { q = formulaQ; qSrc = 'formula' }
      else if (fromSym != null) { q = fromSym; qSrc = 'qFrom' }
      else if (p.estimate) { q = p.estimate.q; qSrc = 'estimate' }
      else if (p.q != null) { q = p.q; qSrc = 'q' }
    }
    if (qOv) { q = ov.q as number; qSrc = 'override' }
    const t = tOv ? (ov.t as number) : p.t
    const overridden = qOv || tOv

    let lvl: RuntimeLvl = p.lvl
    if (qOv || (p.pctOf && tOv)) lvl = p.lvl === 'SM' ? 'SC' : 'I'
    else if (p.lvl === 'SP') {
      const codesOk = p.qFrom ? p.qFrom.codes.every((c) => accepted[`${p.qFrom!.doc}:${c}`]) : false
      if (accepted[p.nr] || codesOk) lvl = 'I'
    }

    const hRaw = q == null ? 0 : q * t
    const inTotal = !p.outside && p.lvl !== 'EXT' && lvl !== 'SM' && q != null
    return { nr: p.nr, q, t, h: inTotal ? hRaw : 0, lvl, inTotal, overridden, hRaw, qSrc, qOverridden: qOv, tOverridden: tOv, base, formulaQ }
  }

  const add = (p: Post, c: PostCalc) => { posts[p.nr] = c; if (c.inTotal) secH.set(p.sec, (secH.get(p.sec) ?? 0) + c.h) }
  // non-% posts first, then % posts in bundle order (they may depend on earlier % posts)
  for (const p of b.posts) if (!p.pctOf) add(p, one(p))
  for (const p of b.posts) if (p.pctOf) add(p, one(p))
  return summarize(b, posts, settings)
}

/** A private reading's figures as the server calculated them (api/review.py, calculate): each post's quantity, its
 * hours and whether they count, and the total. A corrected quantity is the estimator's, as an override is. */
export function reviewCalc(b: ProjectBundle, review: Review): CalcResult {
  const posts: Record<string, PostCalc> = {}
  for (const r of review.posts) {
    const counted = r.included && (r.corrected || (r.lvl !== 'SP' && r.lvl !== 'SM')) && r.q != null
    posts[r.nr] = {
      nr: r.nr, q: r.q, t: r.t, h: counted ? r.h : 0, lvl: r.corrected ? (r.lvl === 'SM' ? 'SC' : 'I') : r.lvl,
      inTotal: counted, overridden: r.corrected, hRaw: (r.q ?? 0) * r.t,
      qSrc: r.pctOf ? 'pct' : r.corrected ? 'override' : r.q == null ? 'none' : 'q',
      qOverridden: r.corrected, tOverridden: false, base: r.pctOf ? r.q ?? 0 : undefined,
    }
  }
  return { ...summarize(b, posts, settingValues(b, { settings: {} })), total: review.hours }
}

/** Sections, level segments, weeks and the posts outside the total, from each post's figures. */
function summarize(b: ProjectBundle, posts: Record<string, PostCalc>, settings: Record<string, number>): CalcResult {
  const sections = b.sections.map((s) => {
    const ps = b.posts.filter((p) => p.sec === s.k)
    const seg = zero(); let h = 0
    for (const p of ps) { const c = posts[p.nr]; if (!c.inTotal) continue; seg[segOf(c.lvl)] += c.h; h += c.h }
    return { k: s.k, name: s.name, h, seg, posts: ps.map((p) => p.nr) }
  })
  const seg = zero(); let total = 0, outside = 0
  for (const s of sections) { total += s.h; (Object.keys(seg) as Seg[]).forEach((k) => (seg[k] += s.seg[k])) }
  const options: string[] = []
  const missing: string[] = []
  for (const p of b.posts) {
    const c = posts[p.nr]
    if (p.outside || !p.unit) { outside += c.hRaw; options.push(p.nr) }
    if (c.lvl === 'SM') missing.push(p.nr)
  }
  const offsite = offsiteSections(b)
  const siteHours = total - sections.filter((s) => offsite.includes(s.k)).reduce((a, s) => a + s.h, 0)
  const mont = Math.max(1, Math.round(settings['mont'] ?? b.crew.mont))
  const hoursPerWeek = settings['hoursPerWeek'] ?? settings['hpw'] ?? b.crew.hoursPerWeek
  const weeks = siteHours > 0 ? Math.max(1, Math.round(siteHours / (mont * hoursPerWeek))) : 0
  return { posts, sections, total, seg, stated: seg.B + seg.R, outside, weeks, mont, siteHours, offsite, hoursPerWeek, missing, options, settings }
}

/** Weeks for another crew size, same rule as computeCalc. */
export const weeksFor = (c: CalcResult, mont: number) => (c.siteHours > 0 ? Math.max(1, Math.round(c.siteHours / (Math.max(1, mont) * c.hoursPerWeek))) : 0)

