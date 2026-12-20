// The projects whose reading has not finished, as GET /api/projects lists them, and the uploads this tab is sending.
// Nothing here is kept in the browser: a reading is found again from the API after the tab is closed.
import { create } from 'zustand'
import { API, isUnfinished, listProjects, privateSession, uploadTender, type Unfinished } from '../projects'
import { useMe } from './me'
import { useStore } from '../state/store'
import { phaseOf, uploadPhase, type Phase, type RunState } from './reading'
import { slugFor, type Drop } from './upload'

/** An upload of this tab: `sent` is the whole percent of its bytes sent so far. */
interface Sending { name: string; drop: Drop; failed: number | null; sent: number }
interface Readings {
  /** The API's list has been read once; until then a project's slug says nothing of whether it is being read. */
  loaded: boolean
  list: Unfinished[]
  sending: Record<string, Sending>
  names: Record<string, string>
  removable: Record<string, boolean>
  editable: Record<string, boolean>
}
export const useReadings = create<Readings>(() => ({ loaded: !API, list: [], sending: {}, names: {}, removable: {}, editable: {} }))

/** The private API lists a role for every assigned tender. */
export const useCanEdit = (id: string | null) => useReadings((s) => !privateSession() || (!!id && s.editable[id] === true))

/** The project list from the API: finished projects to the store's `added`, the others here. */
export async function refreshProjects(): Promise<void> {
  const firms = useMe.getState().me?.firms ?? []
  const ps = (await listProjects()).map((p) => {
    const firm = firms.length > 1 && firms.find((f) => f.id === p.firm)
    return firm ? { ...p, name: `${firm.name} · ${p.name}` } : p
  })
  useStore.setState({ added: ps.filter((p) => !isUnfinished(p)).map((p) => p.id) })
  useReadings.setState({
    loaded: true, list: ps.filter(isUnfinished),
    editable: Object.fromEntries(ps.map((p) => [p.id, p.role === 'editor' || p.role === 'owner'])),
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
  useReadings.setState((s) => ({ sending: { ...s.sending, [slug]: { name: drop.name, drop, failed: null, sent: 0 } } }))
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
  const fresh: Sending = { ...own, failed: null, sent: 0 }
  mark(slug, fresh)
  for (let tries = 0; ; tries++) {
    const { status, run_id } = await uploadTender(slug, own.name, own.drop.files, (part) => useReadings.setState((r) => {
      const s = r.sending[slug]
      const sent = Math.floor(part * 100)
      return s && s.sent !== sent ? { sending: { ...r.sending, [slug]: { ...s, sent } } } : r
    }))
    if (status === 202 && run_id) {
      const entry: Unfinished = { id: slug, name: own.name, run_id, addedAt: new Date().toISOString(), removable: true, reading: { running: true, end: null } }
      useReadings.setState((r) => ({ list: [entry, ...r.list.filter((x) => x.id !== slug)] }))
      mark(slug, null)
      return
    }
    if (UNANSWERED.has(status) && (await kept(slug))) return mark(slug, null)
    if (status !== 409 || tries > 20) return mark(slug, { ...own, failed: status })
    const next = slugFor(own.name, new Set([...taken(), slug]))
    mark(slug, null)
    mark(next, fresh)
    slug = next
    at(slug)
  }
}

/** An upload the API did not answer: nothing did, or the proxy in front of it did. The API may have started its reading
 * and stopped before it could answer, as when a deploy stops the server. */
const UNANSWERED = new Set([0, 502])

/** How long the list is asked after an upload nothing answered: a deploy gives the new server 30 s to answer, and the
 * server before it 30 s more when it does not. Past that, the estimator's own connection is the likelier cause. */
const AWAY = 90_000

/** Whether the API keeps the project slug, read from its list once it answers again; false when it has not answered
 * within AWAY. */
async function kept(slug: string): Promise<boolean> {
  const end = Date.now() + AWAY
  for (;;) {
    try {
      await refreshProjects()
      return useReadings.getState().list.some((r) => r.id === slug) || useStore.getState().added.includes(slug)
    } catch {
      if (Date.now() > end) return false
      await new Promise((r) => setTimeout(r, 1000))
    }
  }
}

/** The name and phase of a project being uploaded or read, or null for one with a result. */
export function useReadingOf(id: string | undefined): { name: string; phase: Phase; addedAt?: string } | null {
  const sending = useReadings((s) => (id ? s.sending[id] : undefined))
  const entry = useReadings((s) => s.list.find((r) => r.id === id))
  if (sending) return { name: sending.name, phase: uploadPhase(sending.failed) }
  return entry ? { name: entry.name, phase: phaseOf(entry.reading), addedAt: entry.addedAt } : null
}
