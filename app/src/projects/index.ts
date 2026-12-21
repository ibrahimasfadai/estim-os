import type { Manifest, ProjectBundle, ProjectId } from '../types/bundle'
import type { FileCheck, JobState, RunState, RunStatus } from '../app/reading'
import type { Preview } from '../app/preview'

/**
 * The backend that serves pipeline results (api/serve.py), from VITE_ESTIM_API: `/` when the app's own origin serves
 * it, as serve.py does in a deploy and vite's proxy does in ./dev. Set, the app lists and opens only the backend's
 * projects, to a logged-in person. Unset, the three compiled-in projects.
 */
export const API: string | null = import.meta.env.VITE_ESTIM_API
  ? new URL(import.meta.env.VITE_ESTIM_API, location.origin).href.replace(/\/+$/, '')
  : null
const B = API ?? ''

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
export const privateSession = () => session !== undefined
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

/** A 401 from the backend takes the person to log in, and back to this page after. */
function signIn(status: number) {
  if (status === 401 && !SIGNED_OUT.includes(location.pathname)) {
    if (session) return endSession()
    location.assign(logInHere())
  }
}
/** fetch for the backend. */
export async function api(url: string, init?: RequestInit, denied: '/projekt' | '/nytt?avslutad' = '/projekt'): Promise<Response> {
  const headers = new Headers(init?.headers)
  const tab = session
  let signal = init?.signal
  if (tab) {
    headers.set('X-Estim-Session', tab.id)
    signal = signal ? AbortSignal.any([signal, tab.controller.signal]) : tab.controller.signal
  }
  const r = await fetch(url, { ...init, headers, signal })
  if (tab !== session || tab?.controller.signal.aborted) return new Response(null, { status: 401 })
  if (session && r.status === 403) {
    const read = (init?.method ?? 'GET') === 'GET' && (url.startsWith(`${B}/api/projects/`) || url.startsWith(`${B}/b/`))
    if (denied === '/projekt' && read) sessionStorage.setItem(REFUSED, '1')
    leave(denied)
  }
  signIn(r.status)
  return r
}

/** Lazy-loaded bundles, one chunk per project. Each module default-exports a ProjectBundle. A build for the backend
 * has none: its files are served to anyone, and only the backend gives out a project, to a logged-in person. */
const loaders: Record<ProjectId, () => Promise<{ default: ProjectBundle }>> = import.meta.env.VITE_ESTIM_API ? {} : {
  kolven: () => import('./kolven'),
  ekorren: () => import('./ekorren'),
  fageln: () => import('./fageln'),
}
export const PROJECT_IDS: ProjectId[] = ['kolven', 'ekorren', 'fageln']

/** One entry of GET /api/projects: a project with a finished run, one whose reading has not finished, or a private
 * upload whose files are not all sent. `removable`: the app uploaded it, so the server removes it. */
interface Access { firm?: string; role?: 'viewer' | 'editor' | 'owner' }
export interface Finished extends Access { id: ProjectId; name: string; run_id: string; addedAt: string; removable: boolean; posts: number; hours: number; changes: number }
export interface Unfinished extends Access { id: ProjectId; name: string; run_id: string; addedAt: string; removable: boolean; reading: RunState }
export interface Unsent extends Access { id: ProjectId; name: string; run_id: null; addedAt: string; removable: boolean; upload: 'open' }
export type Listed = Finished | Unfinished | Unsent
export const isUnfinished = (p: Listed): p is Unfinished => 'reading' in p
export const isUnsent = (p: Listed): p is Unsent => 'upload' in p
// A stalled connection must retire live progress just as a failed request does.
const statusTimeout = () => AbortSignal.timeout(15_000)
export const listProjects = (): Promise<Listed[]> => getJson(`${API}/api/projects`, undefined, statusTimeout())

export const runPath = (slug: string, run: string) => `${API}/api/projects/${encodeURIComponent(slug)}/runs/${encodeURIComponent(run)}`
/** A new project from a tender's files, each under its path in the tender folder (POST /api/projects/<slug>). `sent`
 * is told the part of the bytes sent, from 0 to 1, as it grows; fetch tells none, so XMLHttpRequest sends it. The
 * status, and the run id once its reading has started (202); 409 when the slug is taken. 0 when nothing answered. */
export function uploadTender(slug: string, name: string, files: { path: string; file: File }[], sent: (part: number) => void): Promise<{ status: number; run_id?: string }> {
  const body = new FormData()
  for (const f of files) body.append('file', f.file, f.path)
  return new Promise((done) => {
    const x = new XMLHttpRequest()
    x.upload.onprogress = (e) => { if (e.lengthComputable && e.total) sent(e.loaded / e.total) }
    x.onloadend = () => {
      signIn(x.status)
      try {
        done({ status: x.status, run_id: x.status === 202 ? (JSON.parse(x.responseText) as { run_id: string }).run_id : undefined })
      } catch {
        done({ status: 0 })
      }
    }
    try {
      x.open('POST', `${API}/api/projects/${encodeURIComponent(slug)}?name=${encodeURIComponent(name)}`)
      x.send(body)
    } catch {
      done({ status: 0 })
    }
  })
}
/** Only the open reading asks for tender text. Other screens poll for progress alone. */
export async function runStatus(slug: string, run: string, version?: string) {
  let attempt: string | undefined
  const url = runPath(slug, run) + (version ? `?preview=${encodeURIComponent(version)}` : '')
  const s = await getJson<RunStatus & { preview?: Preview | string }>(url, (r) => { attempt = r.headers.get('X-Reading-Attempt') ?? undefined }, statusTimeout())
  return { ...s, attempt }
}
interface Bills {
  jobs: number
  usd: string
  known: number
  late: number
  failed: number
  held: number
  reserved_usd: string | null
  unknown: number
  missing: number
  denied: number
}

interface Progress {
  timeline: {
    now: string
    submitted: string
    sealed: string | null
    progress: string | null
    finished: string | null
    expired: boolean
    queue_seconds: number | null
    first_source_ms: number | null
    refusal: 'paused' | 'day' | 'month' | 'experiment' | 'busy' | null
    attempts: {
      phase: 'pending_verification' | 'reading'
      started: string
      heartbeat: string | null
      wait_seconds: number
      ended: string | null
      outcome: 'sealed' | 'expired' | 'stopped' | 'completed' | null
    }[]
  }
  operator?: boolean
  operations?: { job: Bills; firm: Bills; expires: string }
  state: JobState
  running: boolean
  run_id: string
  tender: string
  own: boolean
  reason: string | null
  steps: number
  failure: { step?: string; section?: string; reason?: string; file?: string } | null
  total_bytes: number
  verified_bytes: number
  total_files: number
  verified_files: number
  processed: number
  total: number | null
  requirements: number
  tallies: number
  files: FileCheck[] | null
  draft: { nr: string; name: string; q: number | null; unit: string }[] | null
  preview?: Preview | string
}

export const jobStatus = (slug: string, run: string, version = 'latest', inspect = false) =>
  getJson<Progress>(`${runPath(slug, run)}?preview=${encodeURIComponent(version)}${inspect ? '&operations=1' : ''}`, undefined, statusTimeout())

export const previewPage = (preview: Preview, d: string, p: number) =>
  `${runPath(preview.slug, preview.run_id)}/preview/page?${new URLSearchParams({ attempt: preview.attempt, d, p: String(p) })}`
/** Cancel or continue a reading; the status the API answered, 0 when nothing answered. */
export const runAction = (slug: string, run: string, act: 'cancel' | 'retry', attempt: string): Promise<number> =>
  // Starting a reader can take up to 60 seconds (api/reading.py).
  api(`${runPath(slug, run)}/${act}`, { method: 'POST', headers: { 'X-Reading-Attempt': attempt }, signal: AbortSignal.timeout(75_000) }).then((r) => r.status, () => 0)

/** Remove a project and all the server keeps of it (DELETE /api/projects/<slug>): 204 when removed, 404 when there was
 * nothing, 409 while it is read; 0 when nothing answered. */
export const deleteProject = (slug: string): Promise<number> =>
  api(`${API}/api/projects/${encodeURIComponent(slug)}`, { method: 'DELETE' }).then((r) => r.status, () => 0)

const runs = sessionMap<ProjectId, string>()
/** The run a backend bundle came from (X-Run-Id). Every change names it. */
export const runOf = (id: ProjectId) => runs.get(id)

async function getJson<T>(url: string, onOk?: (r: Response) => void, signal?: AbortSignal): Promise<T> {
  const r = await api(url, { signal })
  if (!r.ok) throw new Error(`${r.status} ${url}`)
  onOk?.(r)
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
  const read = () => getJson<ProjectBundle>(`${API}/api/projects/${encodeURIComponent(id)}`, (r) => runs.set(id, r.headers.get('X-Run-Id') ?? ''), statusTimeout())
  try { return await read() } catch {
    await new Promise((resolve) => setTimeout(resolve, 1000))
    return read()
  }
}
export function loadBundle(id: ProjectId): Promise<ProjectBundle> {
  return cached(cache, id, API
    ? () => backendBundle(id)
    : () => loaders[id]().then((m) => m.default))
}
const mcache = sessionMap<ProjectId, Promise<Manifest>>()
export function loadManifest(id: ProjectId): Promise<Manifest> {
  return cached(mcache, id, () => getJson(`${B}/b/${id}/manifest.json`))
}
/** Forget what this tab loaded of a removed project, so a new project of the same slug is loaded anew. */
export function forgetLoaded(id: ProjectId) {
  cache.delete(id)
  mcache.delete(id)
  runs.delete(id)
}
/** Asset URLs by convention (pipeline output). Pages are 1-based. */
export const asset = {
  page: (id: ProjectId, doc: string, p: number) => `${B}/b/${id}/pages/${doc}-${p}.webp`,
  thumb: (id: ProjectId, doc: string, p: number) => `${B}/b/${id}/thumbs/${doc}-${p}.webp`,
  lines: (id: ProjectId, doc: string) => `${B}/b/${id}/lines/${doc}.json`,
  dzi: (id: ProjectId, doc: string) => `${B}/b/${id}/tiles/${doc}.dzi`,
  sym: (id: ProjectId, doc: string) => `${B}/b/${id}/sym/${doc}.json`,
  table: (id: ProjectId, doc: string) => `${B}/b/${id}/tables/${doc}.json`,
  /** The file check the result was built with (pipeline/README.md, b/files.json); a result built before has none. */
  files: (id: ProjectId) => `${B}/b/${id}/files.json`,
  /** The pages that overlap that the result was built with (pipeline/README.md, b/overlaps.json); a result built before has none. */
  overlaps: (id: ProjectId) => `${B}/b/${id}/overlaps.json`,
  /** The guide counts and the posts that rest on them (pipeline/README.md, b/guides.json); a result built before has none. */
  guides: (id: ProjectId) => `${B}/b/${id}/guides.json`,
}
/** With the backend any slug may be a project; the backend answers 404 for one it does not have. */
export const isProjectId = (s: string | undefined): s is ProjectId => !!s && (!!API || PROJECT_IDS.includes(s))
