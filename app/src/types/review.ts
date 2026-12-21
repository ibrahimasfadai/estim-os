/** A private reading's figures and decisions, as GET /api/projects/<slug>/runs/<run>/review answers them
 * (api/review.py, replay). The server calculates every figure; the screens read them through lib/calc.ts reviewCalc. */
import type { CheckItem, Flag, Krav, Post, Product, Rect } from './bundle'

/** A post as the server calculated it: its quantity after the last correction, its hours, whether they count, the
 * quantity the reading gave, and whether the reading gave none. */
export interface ReviewPost extends Post { h: number; included: boolean; corrected: boolean; whole: boolean; original: number | null; missing: boolean }
/** A final citation: its quote, and the boxes of the quote on its page. */
export interface Cited { d: string; p: number; line: number; endLine: number; q: string; name: string; boxes: Rect[]; ar: number; ocr: boolean }
/** A saved decision: a quantity correction (nr) or an approval. */
export interface Decision { seq: number; at: string; who: string; revision: string; nr: string | null; before: number | null; quantity: number | null }
export interface Review {
  role: 'owner' | 'editor' | 'viewer'
  /** What a decision is made on: a correction or approval of another revision is refused. */
  revision: string
  approved: boolean
  attempt: string
  /** The posts that hold the download back: the reading gave no quantity and none is saved. */
  blocked: string[]
  hours: number
  posts: ReviewPost[]
  /** A purchase the reading could not confirm has no count. */
  products: Product[]
  sources: Cited[]
  /** The document codes the tender's page text prints as words, which a private reading keeps in place of that text;
   * null for a reading with no checkpoint. */
  printed: string[] | null
  history: Decision[]
  name: string
  krav: Krav[]
  flags: Flag[]
  checklist: CheckItem[]
}
