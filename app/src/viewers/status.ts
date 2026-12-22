/** What points at a page, as Underlag and Översikt count it. */
import type { Doc, ProjectBundle } from '../types/bundle'
import { pageIndex, pageKey } from './pageIndex'

/** A post points at the page, only something else does, or nothing. */
export function pageState(b: ProjectBundle, doc: Doc, p: number): 'link' | 'krav' | null {
  const items = pageIndex(b).get(pageKey(doc.id, p)) ?? []
  return items.some((x) => x.kind === 'p') ? 'link' : items.length ? 'krav' : null
}

/** The el discipline's groups: on such a document an unlinked page may be something the calc missed. Decided by the
 * document's group only. */
const EL_GROUPS = ['EL', 'Original', 'Beskrivning', 'Produktblad']
export const toReview = (d: Doc) => d.relevant && EL_GROUPS.includes(d.group)
