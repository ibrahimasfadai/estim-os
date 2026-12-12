import type { Manifest, ProjectBundle, ProjectId } from '../types/bundle'
import type { RunState, RunStatus } from '../app/reading'

/**
 * The backend that serves pipeline results (api/serve.py), from VITE_ESTIM_API, e.g. http://127.0.0.1:8787.
 * Set, the app lists and opens only the backend's projects. Unset, the three compiled-in projects.
 */
export const API: string | null = import.meta.env.VITE_ESTIM_API?.replace(/\/+$/, '') || null
const B = API ?? ''

/** Lazy-loaded bundles, one chunk per project. Each module default-exports a ProjectBundle. */
const loaders: Record<ProjectId, () => Promise<{ default: ProjectBundle }>> = {
  kolven: () => import('./kolven'),
  ekorren: () => import('./ekorren'),
  fageln: () => import('./fageln'),
}
export const PROJECT_IDS: ProjectId[] = ['kolven', 'ekorren', 'fageln']

/** One entry of GET /api/projects: a project with a finished run, or one whose reading has not finished. */
export interface Finished { id: ProjectId; name: string; run_id: string; addedAt: string; posts: number; hours: number; changes: number }
export interface Unfinished { id: ProjectId; name: string; run_id: string; addedAt: string; reading: RunState }
export type Listed = Finished | Unfinished
export const isUnfinished = (p: Listed): p is Unfinished => 'reading' in p
export const listProjects = (): Promise<Listed[]> => getJson(`${API}/api/projects`)

const runPath = (slug: string, run: string) => `${API}/api/projects/${encodeURIComponent(slug)}/runs/${encodeURIComponent(run)}`
/** A new project from a tender's files, each under its path in the tender folder (POST /api/projects/<slug>). The
 * status, and the run id once its reading has started (202); 409 when the slug is taken. 0 when nothing answered. */
export async function uploadTender(slug: string, name: string, files: { path: string; file: File }[]): Promise<{ status: number; run_id?: string }> {
  const body = new FormData()
  for (const f of files) body.append('file', f.file, f.path)
  try {
    const r = await fetch(`${API}/api/projects/${encodeURIComponent(slug)}?name=${encodeURIComponent(name)}`, { method: 'POST', body })
    return { status: r.status, run_id: r.status === 202 ? ((await r.json()) as { run_id: string }).run_id : undefined }
  } catch {
    return { status: 0 }
  }
}
export const runStatus = (slug: string, run: string): Promise<RunStatus> => getJson(runPath(slug, run))
/** Cancel or continue a reading; the status the API answered, 0 when nothing answered. */
export const runAction = (slug: string, run: string, act: 'cancel' | 'retry'): Promise<number> =>
  fetch(`${runPath(slug, run)}/${act}`, { method: 'POST' }).then((r) => r.status, () => 0)

const runs = new Map<ProjectId, string>()
/** The run a backend bundle came from (X-Run-Id). Every change names it. */
export const runOf = (id: ProjectId) => runs.get(id)

async function getJson<T>(url: string, onOk?: (r: Response) => void): Promise<T> {
  const r = await fetch(url)
  if (!r.ok) throw new Error(`${r.status} ${url}`)
  onOk?.(r)
  return r.json()
}
/** Cached per id; a failed load is forgotten so the next call asks again. */
function cached<T>(cache: Map<ProjectId, Promise<T>>, id: ProjectId, load: () => Promise<T>): Promise<T> {
  if (!cache.has(id)) cache.set(id, load().catch((e) => { cache.delete(id); throw e }))
  return cache.get(id)!
}
const cache = new Map<ProjectId, Promise<ProjectBundle>>()
export function loadBundle(id: ProjectId): Promise<ProjectBundle> {
  return cached(cache, id, API
    ? () => getJson(`${API}/api/projects/${encodeURIComponent(id)}`, (r) => runs.set(id, r.headers.get('X-Run-Id') ?? ''))
    : () => loaders[id]().then((m) => m.default))
}
const mcache = new Map<ProjectId, Promise<Manifest>>()
export function loadManifest(id: ProjectId): Promise<Manifest> {
  return cached(mcache, id, () => getJson(`${B}/b/${id}/manifest.json`))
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
}
/** With the backend any slug may be a project; the backend answers 404 for one it does not have. */
export const isProjectId = (s: string | undefined): s is ProjectId => !!s && (!!API || PROJECT_IDS.includes(s))
