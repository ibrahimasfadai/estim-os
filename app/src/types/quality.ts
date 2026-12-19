import type { Post, Ref } from './bundle'

/** pipeline/read.py sends bundle.ts verbatim to the legacy reader. Keep opt-in results out of its prompt. */
declare module './bundle' {
  interface Krav {
    rowContext?: Ref // wider table excerpt, separate from the model's evidence
  }
  interface Product {
    materialIds?: string[] // material requirements covered by this purchase, when recorded
    estimate?: Post['estimate']
  }
  interface ProjectBundle {
    qualityReview?: QualityReview
  }
}

export type ReviewReason = 'unassigned' | 'purchase' | 'outside' | 'missing' | 'zero' | 'base'
export interface QualityReview {
  /** Frozen at delivery. An edit or sign-off changes neither the original warning nor its evidence. */
  unresolved: Record<string, ReviewReason>
  missingMaterials: Record<string, string[]>
  calculations?: Record<string, QuantityCalculation>
  unresolvedTallies: number
  undocumentedAssumptions: number
  assumedPurchases: number
}

/** Reading-time check from pipeline/calculations.py. A null total leaves the parts uncombined. */
export interface QuantityCalculation {
  status: 'supported' | 'open'
  code: string
  reason: string
  proposed: number | null
  unit: string
  total: number | null
  delta: number | null    // proposed minus total, independent of any check counts
  parts: {
    index: number
    row?: string          // exact counts row, independent of index
    role: 'add' | 'check' | 'other' | 'open'
    action: string; item: string; spec: string; location: string
    what: string; n: number | null; unit: string
  }[]
}
