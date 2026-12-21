/** Page status as shown in Underlag. Derived from the doc's page status and what points at the page. */
import type { Doc, ProjectBundle } from '../types/bundle'
import { pageIndex, pageKey } from './pageIndex'

export type PState = 'link' | 'krav' | 'read' | 'image' | 'info' | 'none'

export function pageState(b: ProjectBundle, doc: Doc, p: number): PState {
  const items = pageIndex(b).get(pageKey(doc.id, p)) ?? []
  if (items.some((x) => x.kind === 'p')) return 'link'
  if (items.length) return 'krav'
  const s = doc.pages[p - 1]?.status ?? 'read'
  if (s === 'info' || !doc.relevant) return 'info'
  if (s === 'image') return 'image'
  if (s === 'none') return 'none'
  return 'read'
}

/** Documents from the el discipline: an unlinked page here may be something the calc missed. Decided by the document's group only. */
export const EL_GROUPS = ['EL', 'Original', 'Beskrivning', 'Produktblad']
export const isElDoc = (d: Doc) => EL_GROUPS.includes(d.group)

/** El words found on a page of another discipline (scripts/el-ord.ts). */
export const elWordsOn = (b: ProjectBundle, d: Doc, p: number): string[] => b.elOrd?.[d.id]?.[p] ?? []

/** Unlinked page that an estimator should look at: an el document's page, or another discipline's page with el words. */
export const toReview = (b: ProjectBundle, d: Doc, p: number, s: PState) =>
  (s === 'read' || s === 'info' || s === 'none') && ((isElDoc(d) && d.relevant) || elWordsOn(b, d, p).length > 0)
