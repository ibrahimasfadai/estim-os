import type { RuntimeLvl } from './bundle'
export type Seg = 'B' | 'R' | 'A' | 'I' | 'S'
export interface PostCalc {
  nr: string
  q: number | null        // effective quantity (override > formula > qFrom > estimate > q)
  t: number               // effective h/unit (or rate for % posts)
  h: number               // hours = q * t (0 when q is null or post is outside)
  lvl: RuntimeLvl         // effective level after overrides
  inTotal: boolean
  overridden: boolean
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
}
