import type { Manifest, ProjectBundle, ProjectId } from '../types/bundle'
import type { FileCheck, JobState, RunState } from '../app/reading'
import type { Bid } from '../app/bid'

// The app's own origin serves the API and the results (api/serve.py): serve.py itself in a deploy, vite's proxy in ./dev.

/** The screens a person who is not logged in reaches: log in, where they also ask Google for the email that sets a
 * password. */
export const SIGNED_OUT = ['/logga-in']

// The session id identifies the tab's login. Only the HttpOnly cookie authenticates it.
const caches: Map<unknown, unknown>[] = []
export function sessionMap<K, V>() {
  const map = new Map<K, V>()
  caches.push(map)
  return map
}

let session: { id: string; expired: () => void; controller: AbortController } | undefined
export function bindSession(id: string, expired: () => void) {
  if (id !== session?.id) session = { id, expired, controller: new AbortController() }
}

export function leave(to: string) {
  document.title = 'estim'
  document.body.hidden = true
  location.replace(to)
}

/** Log in, then back to this page. */
export const logInHere = () => `/logga-in?till=${encodeURIComponent(location.pathname + location.search + location.hash)}`

/** The tab's session ended, by a 401 or a log-in or log-out in another tab: its requests stop, what it loaded is
 * forgotten, and it goes to log in. */
export function endSession() {
  if (!session || SIGNED_OUT.includes(location.pathname)) return
  session.controller.abort()
  session.expired()
  for (const cache of caches) cache.clear()
}

/** sessionStorage: this tab was sent to the list because the server refused to show it a project; the list says so.
 * A refused change or delete of a project the person can open moves without it. */
export const REFUSED = 'estim:refused'

/** fetch for the backend. A 401 takes the person to log in, and back to this page after. A 403 leaves for `denied`; null
 * stays, for a page of a project already open (D62). */
export async function api(url: string, init?: RequestInit, denied: '/projekt' | '/nytt?avslutad' | null = '/projekt'): Promise<Response> {
  const headers = new Headers(init?.headers)
  const tab = session
  let signal = init?.signal
  if (tab) {
    headers.set('X-Estim-Session', tab.id)
    signal = signal ? AbortSignal.any([signal, tab.controller.signal]) : tab.controller.signal
  }
  const r = await fetch(url, { ...init, headers, signal })
  if (tab !== session || tab?.controller.signal.aborted) return new Response(null, { status: 401 })
  if (session && r.status === 403 && denied) {
    const read = (init?.method ?? 'GET') === 'GET' && (url.startsWith('/api/projects/') || url.startsWith('/b/'))
    if (denied === '/projekt' && read) sessionStorage.setItem(REFUSED, '1')
    leave(denied)
  }
  if (r.status === 401 && !SIGNED_OUT.includes(location.pathname)) {
    if (session) endSession()
    else location.assign(logInHere())
  }
  return r
}

/** One entry of GET /api/projects: a reading that is done, one that has not finished, or an upload whose files are not
 * all sent. `removable`: the server lets this person remove it. `bid`: the bid status, null when none was set. */
interface Access { firm?: string; role?: 'viewer' | 'editor' | 'owner'; bid?: Bid | null }
/** A reading that is done. The server calculates its figures (api/review.py), and its client, place and tender date are
 * the result's. */
export interface Delivered extends Access { id: ProjectId; name: string; run_id: string; addedAt: string; removable: boolean; managed: true; client: string; place: string; deadline: string }
export interface Unfinished extends Access { id: ProjectId; name: string; run_id: string; addedAt: string; removable: boolean; reading: RunState }
export interface Unsent extends Access { id: ProjectId; name: string; run_id: null; addedAt: string; removable: boolean; upload: 'open' }
export type Listed = Delivered | Unfinished | Unsent
export const isDelivered = (p: Listed): p is Delivered => 'managed' in p
export const isUnfinished = (p: Listed): p is Unfinished => 'reading' in p
export const isUnsent = (p: Listed): p is Unsent => 'upload' in p
// A stalled connection must retire live progress just as a failed request does.
const statusTimeout = () => AbortSignal.timeout(15_000)
export const listProjects = (): Promise<Listed[]> => getJson('/api/projects', statusTimeout())

export const runPath = (slug: string, run: string) => `/api/projects/${encodeURIComponent(slug)}/runs/${encodeURIComponent(run)}`
/** A reading as GET /api/projects/<slug>/runs/<run_id> answers it (api/uploads.py, job). `read` is the pages read
 * so far by file name; `step` the named step the reading has reached once its files are read. */
export interface Progress {
  state: JobState
  running: boolean
  run_id: string
  tender: string
  own: boolean
  reason: string | null
  steps: number
  step: 'facts' | 'build' | 'link' | null
  refusal: 'paused' | 'day' | 'month' | 'experiment' | 'busy' | null
  failure: { step?: string; section?: string; reason?: string; file?: string } | null
  /** A stopped reading that this person may continue from the answers it has. */
  resumable: boolean
  total_bytes: number
  verified_bytes: number
  total_files: number
  processed: number
  total: number | null
  read: Record<string, number>
  files: FileCheck[] | null
}

export const jobStatus = (slug: string, run: string) => getJson<Progress>(runPath(slug, run), statusTimeout())
/** Cancel or continue a reading; the status the API answered, 0 when nothing answered. */
export const runAction = (slug: string, run: string, act: 'cancel' | 'retry'): Promise<number> =>
  api(`${runPath(slug, run)}/${act}`, { method: 'POST', signal: AbortSignal.timeout(75_000) }).then((r) => r.status, () => 0)

/** Remove a project and all the server keeps of it (DELETE /api/projects/<slug>): 204 when removed, 404 when there was
 * nothing, 409 while it is read; 0 when nothing answered. */
export const deleteProject = (slug: string): Promise<number> =>
  api(`/api/projects/${encodeURIComponent(slug)}`, { method: 'DELETE' }).then((r) => r.status, () => 0)

async function getJson<T>(url: string, signal?: AbortSignal): Promise<T> {
  const r = await api(url, { signal })
  if (!r.ok) throw new Error(`${r.status} ${url}`)
  return r.json()
}
/** Cached per id; a failed load is forgotten so the next call asks again. */
function cached<T>(cache: Map<ProjectId, Promise<T>>, id: ProjectId, load: () => Promise<T>): Promise<T> {
  if (!cache.has(id)) cache.set(id, load().catch((e) => { cache.delete(id); throw e }))
  return cache.get(id)!
}
const cache = sessionMap<ProjectId, Promise<ProjectBundle>>()
/** The header, sidebar and open project share this request. Retry a lost result once for all three. */
async function backendBundle(id: ProjectId): Promise<ProjectBundle> {
  const read = () => getJson<ProjectBundle>(`/api/projects/${encodeURIComponent(id)}`, statusTimeout())
  try { return await read() } catch {
    await new Promise((resolve) => setTimeout(resolve, 1000))
    return read()
  }
}
export function loadBundle(id: ProjectId): Promise<ProjectBundle> {
  return cached(cache, id, () => backendBundle(id))
}
const mcache = sessionMap<ProjectId, Promise<Manifest>>()
export function loadManifest(id: ProjectId): Promise<Manifest> {
  return cached(mcache, id, () => getJson(`/b/${id}/manifest.json`))
}
/** Forget what this tab loaded of a removed project, so a new project of the same slug is loaded anew. */
export function forgetLoaded(id: ProjectId) {
  cache.delete(id)
  mcache.delete(id)
}
/** Asset URLs by convention (pipeline output). Pages are 1-based. */
export const asset = {
  page: (id: ProjectId, doc: string, p: number) => `/b/${id}/pages/${doc}-${p}.webp`,
  /** The file check the result was built with (pipeline/README.md, b/files.json); a result built before has none. */
  files: (id: ProjectId) => `/b/${id}/files.json`,
}
