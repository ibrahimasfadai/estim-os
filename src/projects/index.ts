import type { Manifest, ProjectBundle, ProjectId } from '../types/bundle'

/** Lazy-loaded bundles, one chunk per project. Each module default-exports a ProjectBundle. */
const loaders: Record<ProjectId, () => Promise<{ default: ProjectBundle }>> = {
  kolven: () => import('./kolven'),
  ekorren: () => import('./ekorren'),
  fageln: () => import('./fageln'),
}
export const PROJECT_IDS: ProjectId[] = ['kolven', 'ekorren', 'fageln']
const cache = new Map<ProjectId, Promise<ProjectBundle>>()
export function loadBundle(id: ProjectId): Promise<ProjectBundle> {
  if (!cache.has(id)) cache.set(id, loaders[id]().then((m) => m.default))
  return cache.get(id)!
}
const mcache = new Map<ProjectId, Promise<Manifest>>()
export function loadManifest(id: ProjectId): Promise<Manifest> {
  if (!mcache.has(id)) mcache.set(id, fetch(`/b/${id}/manifest.json`).then((r) => r.json()))
  return mcache.get(id)!
}
/** Asset URLs by convention (pipeline output). Pages are 1-based. */
export const asset = {
  page: (id: ProjectId, doc: string, p: number) => `/b/${id}/pages/${doc}-${p}.webp`,
  thumb: (id: ProjectId, doc: string, p: number) => `/b/${id}/thumbs/${doc}-${p}.webp`,
  lines: (id: ProjectId, doc: string) => `/b/${id}/lines/${doc}.json`,
  dzi: (id: ProjectId, doc: string) => `/b/${id}/tiles/${doc}.dzi`,
  sym: (id: ProjectId, doc: string) => `/b/${id}/sym/${doc}.json`,
  table: (id: ProjectId, doc: string) => `/b/${id}/tables/${doc}.json`,
}
export const isProjectId = (s: string | undefined): s is ProjectId => !!s && (PROJECT_IDS as string[]).includes(s)
