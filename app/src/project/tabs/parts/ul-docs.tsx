// Owner: U3. Document order for the Underlag tab.
import type { Doc } from '../../../types/bundle'

const ORDER = ['EL', 'Beskrivning', 'AF', 'Produktblad', 'Övriga', 'Bygg', 'K', 'A', 'Original']

export function orderGroups(docs: Doc[]): [string, Doc[]][] {
  const m = new Map<string, Doc[]>()
  for (const d of docs) m.set(d.group, [...(m.get(d.group) ?? []), d])
  const rank = (g: string) => { const i = ORDER.indexOf(g); return i < 0 ? ORDER.indexOf('A') - 0.5 : i }
  return [...m.entries()].sort((a, z) => rank(a[0]) - rank(z[0]))
}
