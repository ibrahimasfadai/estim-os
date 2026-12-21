// Owner: U3. Document order for the Underlag tab, and what a page gave as Underlag and Översikt count it.
import type { Doc, Manifest, ProjectBundle } from '../../../types/bundle'
import { pageState } from '../../../viewers/status'

const ORDER = ['EL', 'Beskrivning', 'AF', 'Produktblad', 'Övriga', 'Bygg', 'K', 'A', 'Original']

export function orderGroups(docs: Doc[]): [string, Doc[]][] {
  const m = new Map<string, Doc[]>()
  for (const d of docs) m.set(d.group, [...(m.get(d.group) ?? []), d])
  const rank = (g: string) => { const i = ORDER.indexOf(g); return i < 0 ? ORDER.indexOf('A') - 0.5 : i }
  return [...m.entries()].sort((a, z) => rank(a[0]) - rank(z[0]))
}

/** What a page gave. A page read from its picture is scanned whatever it gave. A copy of an earlier page counts there,
 * so it gives null. */
export type PageKind = 'link' | 'krav' | 'info' | 'scan'
export function pageKind(b: ProjectBundle, m: Manifest, d: Doc, p: number): PageKind | null {
  const pg = d.pages[p - 1]
  if (pg.duplicateOf) return null
  if (m.docs[d.id]?.ocr?.includes(p) || pg.status === 'image') return 'scan'
  const s = pageState(b, d, p)
  return s === 'link' || s === 'krav' ? s : 'info'
}
