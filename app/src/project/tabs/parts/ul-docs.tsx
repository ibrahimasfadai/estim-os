// Owner: U3. Document order for the Underlag tab, and what a page gave as Underlag and Översikt count it.
import type { Doc, Manifest, ProjectBundle } from '../../../types/bundle'
import { pageState } from '../../../viewers/status'
import { itemsOn } from '../../../viewers/pageIndex'
import { anbudLists } from '../../../lib/truth'

const ORDER = ['EL', 'Beskrivning', 'AF', 'Produktblad', 'Övriga', 'Bygg', 'K', 'A', 'Original']

/** A list, by its file format or the reading's view of it, never by its text. */
export const isList = (d: Pick<Doc, 'view' | 'kind'>) => d.view === 'table' || d.kind === 'xlsx'
/** A drawing, by the reading's view of it or the title block it read (doc.sheet), never by its text. */
export const isDrawing = (d: Pick<Doc, 'view' | 'sheet'>) => d.view === 'deepzoom' || !!d.sheet

export function orderGroups(docs: Doc[]): [string, Doc[]][] {
  const m = new Map<string, Doc[]>()
  for (const d of docs) m.set(d.group, [...(m.get(d.group) ?? []), d])
  const rank = (g: string) => { const i = ORDER.indexOf(g); return i < 0 ? ORDER.indexOf('A') - 0.5 : i }
  return [...m.entries()].sort((a, z) => rank(a[0]) - rank(z[0]))
}

const asked = new WeakMap<ProjectBundle, Set<string>>()
/** The items Frågor och risker lists, its questions and its risks, by selection key. */
function listed(b: ProjectBundle): Set<string> {
  let s = asked.get(b)
  if (!s) { const l = anbudLists(b); s = new Set([...l.fragor, ...l.forbehall].map((x) => x.sel)); asked.set(b, s) }
  return s
}

/** What a page gave. A page read from its picture is scanned whatever it gave. A page a post, a question or a risk quotes
 * gave posts (reference design §9: the one-file legend names it Gav poster with its parts). A copy of an earlier page
 * counts there, so it gives null. */
export type PageKind = 'link' | 'krav' | 'info' | 'scan'
export function pageKind(b: ProjectBundle, m: Manifest, d: Doc, p: number): PageKind | null {
  const pg = d.pages[p - 1]
  if (pg.duplicateOf) return null
  if (m.docs[d.id]?.ocr?.includes(p) || pg.status === 'image') return 'scan'
  const s = pageState(b, d, p)
  if (s === 'link' || itemsOn(b, d.id, p).some((x) => listed(b).has(x.key))) return 'link'
  return s === 'krav' ? 'krav' : 'info'
}
