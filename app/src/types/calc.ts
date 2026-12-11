import type { RuntimeLvl } from './bundle'
export type Seg = 'B' | 'R' | 'A' | 'I' | 'S'
/** Where the effective quantity came from. */
export type QtySource = 'override' | 'formula' | 'qFrom' | 'estimate' | 'q' | 'pct' | 'none'
export interface PostCalc {
  nr: string
  q: number | null        // effective quantity (override > formula > qFrom > estimate > q)
  t: number               // effective h/unit (or rate for % posts)
  h: number               // hours = q * t (0 when q is null or post is outside)
  lvl: RuntimeLvl         // effective level after overrides
  inTotal: boolean
  overridden: boolean
  // ---- extensions (U2) ----
  hRaw: number            // q * t regardless of total membership (options show their hours)
  qSrc: QtySource
  qOverridden: boolean
  tOverridden: boolean
  /** % posts: the hours the rate applies to (before any quantity override). */
  base?: number
  /** Formula posts: the formula's own value, also when overridden. */
  formulaQ?: number | null
}
export interface SectionCalc { k: string; name: string; h: number; seg: Record<Seg, number>; posts: string[] }
export interface CalcResult {
  posts: Record<string, PostCalc>
  sections: SectionCalc[]
  total: number            // hours in total
  seg: Record<Seg, number> // hours by level segment
  stated: number           // B + R hours ("står i underlaget eller är räknat")
  outside: number          // hours of options/outside posts
  weeks: number            // site hours / (mont * hoursPerWeek), rounded
  mont: number
  // ---- extensions (U2) ----
  siteHours: number        // total minus off-site sections (projektering)
  offsite: string[]        // section keys counted as off-site
  hoursPerWeek: number
  missing: string[]        // posts without quantity (SM, not set by the estimator), outside the total
  options: string[]        // outside/option posts in bundle order
  settings: Record<string, number>  // effective setting values (bundle defaults + estimator changes)
}
