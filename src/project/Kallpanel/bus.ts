/** Lets code outside the ProjectProvider (the search modal in the header) open a ref in the Källpanel.
 * The ref waits here until a mounted Källpanel picks it up. */
import type { Ref } from '../../types/bundle'

let pending: { ref: Ref; sel: string | null } | null = null
const subs = new Set<() => void>()

export function requestOpen(ref: Ref, sel: string | null = null) {
  pending = { ref, sel }
  subs.forEach((f) => f())
}
export function takePending() { const p = pending; pending = null; return p }
export function onRequest(f: () => void) { subs.add(f); return () => { subs.delete(f) } }
