// The projects whose reading has not finished, as GET /api/projects lists them, and the uploads this tab is sending.
// Nothing here is kept in the browser: a reading is found again from the API after the tab is closed.
import { create } from 'zustand'
import { API, isUnfinished, listProjects, uploadTender, type Unfinished } from '../projects'
import { useStore } from '../state/store'
import { phaseOf, type Phase, type RunState } from './reading'
import { slugFor, type Drop } from './upload'

interface Sending { name: string; drop: Drop; failed: number | null }
interface Readings {
  /** The API's list has been read once; until then a project's slug says nothing of whether it is being read. */
  loaded: boolean
  list: Unfinished[]
  sending: Record<string, Sending>
  names: Record<string, string>
  removable: Record<string, boolean>
}
export const useReadings = create<Readings>(() => ({ loaded: !API, list: [], sending: {}, names: {}, removable: {} }))

/** The project list from the API: finished projects to the store's `added`, the others here. */
export async function refreshProjects(): Promise<void> {
  const ps = await listProjects()
  useStore.setState({ added: ps.filter((p) => !isUnfinished(p)).map((p) => p.id) })
  useReadings.setState({
    loaded: true, list: ps.filter(isUnfinished),
    names: Object.fromEntries(ps.map((p) => [p.id, p.name])), removable: Object.fromEntries(ps.map((p) => [p.id, p.removable])),
  })
}

/** How a reading of this tab or of the list stands now, as the wait screen last read it. */
export function setRunState(slug: string, reading: RunState) {
  const { list } = useReadings.getState()
  const old = list.find((r) => r.id === slug)
  if (old && JSON.stringify(old.reading) !== JSON.stringify(reading)) useReadings.setState({ list: list.map((r) => (r === old ? { ...r, reading } : r)) })
}

const taken = () => {
  const s = useReadings.getState()
  return new Set<string>([...useStore.getState().added, ...s.list.map((r) => r.id), ...Object.keys(s.sending)])
}

/** Send a drop as a new project. `at` is told the project's slug at once, and again when the API had it taken and the
 * next free one is used. The project is in the list once its reading has started; a failed upload stays in this tab,
 * to be sent again with send(). */
export function upload(drop: Drop, at: (slug: string) => void): void {
  const slug = slugFor(drop.name, taken())
  useReadings.setState((s) => ({ sending: { ...s.sending, [slug]: { name: drop.name, drop, failed: null } } }))
  at(slug)
  void send(slug, at)
}

export async function send(slug: string, at: (slug: string) => void): Promise<void> {
  const own = useReadings.getState().sending[slug]
  if (!own) return
  const mark = (s: string, v: Sending | null) => useReadings.setState((r) => {
    const sending = { ...r.sending }
    if (v) sending[s] = v; else delete sending[s]
    return { sending }
  })
  mark(slug, { ...own, failed: null })
  for (let tries = 0; ; tries++) {
    const { status, run_id } = await uploadTender(slug, own.name, own.drop.files)
    if (status === 202 && run_id) {
      const entry: Unfinished = { id: slug, name: own.name, run_id, addedAt: new Date().toISOString(), removable: true, reading: { running: true, end: null } }
      useReadings.setState((r) => ({ list: [entry, ...r.list.filter((x) => x.id !== slug)] }))
      mark(slug, null)
      return
    }
    if (status !== 409 || tries > 20) return mark(slug, { ...own, failed: status })
    const next = slugFor(own.name, new Set([...taken(), slug]))
    mark(slug, null)
    mark(next, own)
    slug = next
    at(slug)
  }
}

/** The name and phase of a project being uploaded or read, or null for one with a result. */
export function useReadingOf(id: string | undefined): { name: string; phase: Phase; addedAt?: string } | null {
  const sending = useReadings((s) => (id ? s.sending[id] : undefined))
  const entry = useReadings((s) => s.list.find((r) => r.id === id))
  if (sending) return { name: sending.name, phase: sending.failed === null ? 'uploading' : 'upload-failed' }
  return entry ? { name: entry.name, phase: phaseOf(entry.reading), addedAt: entry.addedAt } : null
}
