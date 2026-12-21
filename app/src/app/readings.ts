// The projects whose reading has not finished, as GET /api/projects lists them, and the uploads this tab is sending.
// Nothing here is kept in the browser: a reading is found again from the API after the tab is closed.
import { create } from 'zustand'
import { API, isUnfinished, isUnsent, jobStatus, listProjects, privateSession, runStatus, uploadTender, type Unfinished, type Unsent } from '../projects'
import { useMe } from './me'
import { checkedPreview, type Preview } from './preview'
import { useStore } from '../state/store'
import { phaseOf, runState, uploadPhase, type Phase, type RunState, type RunStatus } from './reading'
import { slugFor, type Drop } from './upload'

/** An upload of this tab: `sent` is the whole percent of its bytes sent so far. */
interface Sending { name: string; drop: Drop; failed: number | null; sent: number }
export interface Observed extends Unfinished {
  order?: number
  listChange?: number
  status?: RunStatus & { attempt?: string }
  /** Intake belongs to the run. Keep it when the list sees a retry before its first status arrives. */
  files?: RunStatus['files']
}
interface Readings {
  /** The API's list has been read once; until then a project's slug says nothing of whether it is being read. */
  loaded: boolean
  reconnecting: boolean
  list: Observed[]
  /** Private uploads whose files are not all sent, each continued at /nytt/<id>. */
  unsent: Unsent[]
  sending: Record<string, Sending>
  names: Record<string, string>
  removable: Record<string, boolean>
  editable: Record<string, boolean>
}
export const useReadings = create<Readings>(() => ({ loaded: !API, reconnecting: false, list: [], unsent: [], sending: {}, names: {}, removable: {}, editable: {} }))

/** The private API lists a role for every assigned tender. */
export const useCanEdit = (id: string | null) => useReadings((s) => !privateSession() || (!!id && s.editable[id] === true))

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
  if (job === 'stopped') return reason !== 'reconciliation' || overlap
  return overlap && job === 'reading' && next.job === 'queued'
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
  const ps = (await listProjects()).map((p) => {
    const firm = firms.length > 1 && firms.find((f) => f.id === p.firm)
    if (!firm) return p
    const name = firms.some(f => f.id !== firm.id && f.name === firm.name) ? `${firm.name} · ${firm.id.slice(0, 8)}` : firm.name
    return { ...p, name: `${name} · ${p.name}` }
  })
  const late = order < lastList
  const current = useReadings.getState().list
  const incoming = ps.filter(isUnfinished)
  const list = (late ? current : incoming).map((p) => {
    const matches = (r: Unfinished) => r.id === p.id && r.run_id === p.run_id
    const was = current.find(matches)
    const next = late ? incoming.find(matches)?.reading : p.reading
    if (was?.reading.job && next?.job) {
      if (staleJob(was, next, order) || sameJobState(was.reading, next))
        return { ...p, reading: was.reading, order: was.order, listChange: was.listChange }
      return { ...p, reading: next, order: request, listChange: order }
    }
    if (late) return p
    if (was?.order && was.order > order) return was
    const same = was && JSON.stringify(was.reading) === JSON.stringify(p.reading)
    return { ...p, order, files: was?.files, status: same ? was.status : undefined }
  })
  if (late) return useReadings.setState({ list })
  lastList = order
  useStore.setState({ added: ps.filter((p) => !isUnfinished(p) && !isUnsent(p)).map((p) => p.id) })
  useReadings.setState({
    loaded: true, reconnecting: false, list, unsent: ps.filter(isUnsent),
    editable: Object.fromEntries(ps.map((p) => [p.id, !(isUnfinished(p) && p.reading.job) && (p.role === 'editor' || p.role === 'owner')])),
    names: Object.fromEntries(ps.map((p) => [p.id, p.name])), removable: Object.fromEntries(ps.map((p) => [p.id, p.removable])),
  })
  return ps
}

/** A retry appends another start to the log, even when both starts fell in the same second. */
export const starts = (s: RunStatus) => s.events.filter((e) => e.step === 'run' && e.event === 'start').length

/** Both pollers record progress here. Ignore a late reply after a newer request has already answered.
 * The event log also orders attempts if the server handled two requests out of order. Quotes stay in the screen. */
export async function pollReading(slug: string, run: string, live: () => boolean, version?: string) {
  const order = ++request
  const s = await runStatus(slug, run, version)
  const { list } = useReadings.getState()
  const old = list.find((r) => r.id === slug)
  if (!live() || !old || old.run_id !== run || s.run_id !== run || order < (old.order ?? 0)) return
  const prior = old.status
  if (prior) {
    const advance = starts(s) - starts(prior)
    if (advance < 0) return
    if (advance === 0 && old.reading.end && (!runState(s).end || (!prior.running && s.running))) return
    if (advance === 0 && Date.parse(s.now) < Date.parse(prior.now)) return
  }
  const { preview, ...status } = s
  const updated = { ...old, order, status, files: status.files, reading: runState(status) }
  useReadings.setState({ list: list.map((r) => (r === old ? updated : r)) })
  return { ...status, preview }
}

export async function pollJob(id: string, run: string, prior: Preview | undefined, inspect: boolean, live: () => boolean) {
  const order = ++request
  const s = await jobStatus(id, run, prior?.version, inspect)
  const { list } = useReadings.getState()
  const old = list.find(r => r.id === id && r.run_id === run)
  if (!live() || !old?.reading.job) return
  if (s.tender !== id || s.run_id !== run) throw new Error('wrong reading')
  const reading = { job: s.state, running: s.running, reason: s.reason, end: null }
  if (staleJob(old, reading, order)) return
  const preview = checkedPreview(id, run, s, prior)
  if ((s.preview && !preview) || s.requirements !== (preview?.rows.length ?? 0) ||
      s.tallies !== (preview?.tallies?.length ?? 0) ||
      (preview && (preview.processed !== s.processed || preview.total !== s.total))) throw new Error('inconsistent progress')
  if (!sameJobState(old.reading, reading)) {
    const updated = { ...old, order: request, reading }
    useReadings.setState({ list: list.map(r => r === old ? updated : r) })
  }
  return { ...s, preview }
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
      // A list requested before acceptance can still omit this upload. The initial loader will ask again.
      lastList = ++request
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
