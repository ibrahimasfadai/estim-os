// The projects as GET /api/projects lists them, and how each reading that has not finished stands.
// Nothing here is kept in the browser but whether a finished reading was opened: a reading is found again from the API
// after the tab is closed.
import { create } from 'zustand'
import { isDelivered, isUnfinished, isUnsent, jobStatus, listProjects, type Delivered, type Unfinished, type Unsent } from '../projects'
import { useMe } from './me'
import { useStore } from '../state/store'
import { phaseOf, type Phase, type RunState } from './reading'
import type { Bid } from './bid'

export interface Observed extends Unfinished {
  order?: number
  listChange?: number
}
interface Readings {
  /** The API's list has been read once; until then a project's slug says nothing of whether it is being read. */
  loaded: boolean
  reconnecting: boolean
  list: Observed[]
  /** Uploads whose files are not all sent, each continued at /nytt/<id>. */
  unsent: Unsent[]
  names: Record<string, string>
  removable: Record<string, boolean>
  editable: Record<string, boolean>
  /** Each project's bid status, null when none was set, and whether the person may set it: an editor or owner. */
  bids: Record<string, Bid | null>
  setsBid: Record<string, boolean>
  /** Each project's firm by name, for a person in two or more firms; empty for one. */
  bolag: Record<string, string>
  /** The readings that are done, by project. */
  delivered: Record<string, Delivered>
}
export const useReadings = create<Readings>(() => ({ loaded: false, reconnecting: false, list: [], unsent: [], names: {}, removable: {}, editable: {}, bids: {}, setsBid: {}, bolag: {}, delivered: {} }))

export const useCanEdit = (id: string | null) => useReadings((s) => !!id && s.editable[id] === true)

/** The run of a reading that is done: listed as one, or seen to end in this tab before the list says so. */
export const doneRun = (s: Readings, id: string) =>
  s.delivered[id]?.run_id ?? s.list.find((r) => r.id === id && r.reading.job === 'completed')?.run_id
/** Where this browser remembers that it opened the finished reading `run` of tender `id`. Set on the first
 * open, which shows the reading's summary once (D52, project/ProjectShell.tsx); until then Nästa steg says Ej öppnat
 * (D18). */
export const openedKey = (id: string, run: string) => `estim.summary.${id}.${run}`
/** Whether this browser opened the finished reading `run` of tender `id`; with no run, or storage that cannot be read,
 * as opened. */
export function opened(id: string, run: string | null | undefined): boolean {
  if (!run) return true
  try { return localStorage.getItem(openedKey(id, run)) !== null } catch { return true }
}

let request = 0
let lastList = 0

function staleJob(old: Observed, next: RunState, order: number) {
  const { job, reason, running } = old.reading
  const overlap = order <= (old.order ?? 0)
  if (next.job === 'completed') return false
  if (job === 'completed') return true
  if (next.job === 'stopped') return job === 'stopped' && reason !== next.reason &&
    (next.reason === 'reconciliation' || next.reason === 'expired')
  if (next.job === 'pending_verification') return job !== next.job || (overlap && running && !next.running)
  // A stopped reading that was continued is queued again.
  return overlap && (job === 'stopped' || (job === 'reading' && next.job === 'queued'))
}

const sameJobState = (a: RunState, b: RunState) => a.job === b.job && a.running === b.running && a.reason === b.reason

/** A direct project link has no reading to poll until the first list arrives. Another screen can get it first. */
export async function loadProjects(): Promise<void> {
  let delay = 1000
  while (!useReadings.getState().loaded) {
    try {
      await refreshProjects()
    } catch {
      if (useReadings.getState().loaded) return
      useReadings.setState({ reconnecting: true })
      await new Promise((resolve) => setTimeout(resolve, delay))
      delay = Math.min(delay * 2, 10_000)
    }
  }
}

/** The project list from the API: finished projects to the store's `added`, the others here. */
export async function refreshProjects() {
  const order = ++request
  const firms = useMe.getState().me?.firms ?? []
  const ps = await listProjects()
  const bolag = Object.fromEntries(firms.length > 1 ? ps.flatMap((p) => firms.filter((f) => f.id === p.firm).map((f) => [p.id, f.name])) : [])
  const late = order < lastList
  const current = useReadings.getState().list
  const incoming = ps.filter(isUnfinished)
  const list = (late ? current : incoming).map((p) => {
    const matches = (r: Unfinished) => r.id === p.id && r.run_id === p.run_id
    const was = current.find(matches)
    const next = late ? incoming.find(matches)?.reading : p.reading
    if (was && next) {
      if (staleJob(was, next, order) || sameJobState(was.reading, next))
        return { ...p, reading: was.reading, order: was.order, listChange: was.listChange }
      return { ...p, reading: next, order: request, listChange: order }
    }
    return late ? p : { ...p, order }
  })
  if (late) return useReadings.setState({ list })
  lastList = order
  useStore.setState({ added: ps.filter(isDelivered).map((p) => p.id) })
  useReadings.setState({
    loaded: true, reconnecting: false, list, unsent: ps.filter(isUnsent),
    editable: Object.fromEntries(ps.map((p) => [p.id, !isUnfinished(p) && (p.role === 'editor' || p.role === 'owner')])),
    bids: Object.fromEntries(ps.map((p) => [p.id, p.bid ?? null])),
    setsBid: Object.fromEntries(ps.map((p) => [p.id, p.role === 'editor' || p.role === 'owner'])),
    names: Object.fromEntries(ps.map((p) => [p.id, p.name])), removable: Object.fromEntries(ps.map((p) => [p.id, p.removable])), bolag,
    delivered: Object.fromEntries(ps.filter(isDelivered).map((p) => [p.id, p])),
  })
  return ps
}

export async function pollJob(id: string, run: string, live: () => boolean) {
  const order = ++request
  const s = await jobStatus(id, run)
  const { list } = useReadings.getState()
  const old = list.find(r => r.id === id && r.run_id === run)
  const done = useReadings.getState().delivered[id]?.run_id === run
  if (!live() || !(old || done)) return
  if (s.tender !== id || s.run_id !== run) throw new Error('wrong reading')
  // A reading that is done is listed as a project. Its summary reads the status it ended with.
  if (!old) return s
  const reading = { job: s.state, running: s.running, reason: s.reason }
  if (staleJob(old, reading, order)) return
  if (!sameJobState(old.reading, reading)) {
    const updated = { ...old, order: request, reading }
    useReadings.setState({ list: list.map(r => r === old ? updated : r) })
    // The list gives a finished reading as a project, with its sub-menu
    if (reading.job === 'completed') void refreshProjects().catch(() => {})
  }
  return s
}

/** The name and phase of a project being read, or null for one with a result. */
export function useReadingOf(id: string | undefined): { name: string; phase: Phase } | null {
  const entry = useReadings((s) => s.list.find((r) => r.id === id))
  return entry ? { name: entry.name, phase: phaseOf(entry.reading) } : null
}
