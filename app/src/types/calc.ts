import type { RuntimeLvl } from './bundle'
export type Seg = 'B' | 'R' | 'A' | 'I' | 'S'
export interface PostCalc {
  nr: string
  q: number | null        // the quantity, after the last correction
  t: number               // h/unit (or rate for % posts)
  h: number               // hours = q * t (0 when the post does not count in the total)
  lvl: RuntimeLvl         // the level, after a correction
  inTotal: boolean
  overridden: boolean     // the quantity was corrected
  hRaw: number            // q * t regardless of total membership (options show their hours)
}
export interface SectionCalc { k: string; name: string; h: number; seg: Record<Seg, number>; posts: string[] }
export interface CalcResult {
  posts: Record<string, PostCalc>
  sections: SectionCalc[]
  total: number            // hours in total
  seg: Record<Seg, number> // hours by level segment
  outside: number          // hours of options/outside posts
  options: string[]        // outside/option posts in bundle order
  siteHours: number        // hours minus off-site sections (projektering)
  mont: number             // the crew the result was read with
  hoursPerWeek: number
}
