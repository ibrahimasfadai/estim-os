/** Cached fetches for viewer assets (lines, tables). Each file is fetched once per session. */
import { useEffect, useState } from 'react'
import type { LinesFile, ProjectId, TableFile } from '../types/bundle'
import type { LabelIndex, Overlaps } from '../lib/marks'
import { API, api, asset } from '../projects'

const cache = new Map<string, Promise<unknown>>()
const done = new Map<string, unknown>()

function getJson<T>(url: string): Promise<T | null> {
  if (!cache.has(url)) {
    cache.set(url, api(url).then((r) => (r.ok ? r.json() : null)).catch(() => null).then((v) => { done.set(url, v); return v }))
  }
  return cache.get(url) as Promise<T | null>
}

export const loadLines = (id: ProjectId, doc: string) => getJson<LinesFile>(asset.lines(id, doc))

function useJson<T>(url: string | null): T | null {
  const [v, setV] = useState<T | null>(() => (url ? ((done.get(url) as T) ?? null) : null))
  useEffect(() => {
    if (!url) { setV(null); return }
    if (done.has(url)) { setV(done.get(url) as T); return }
    let live = true
    setV(null)
    getJson<T>(url).then((x) => { if (live) setV(x) })
    return () => { live = false }
  }, [url])
  return v
}

/** Lines of a doc, or null while loading / when the doc has no text layer. */
export const useLines = (id: ProjectId, doc: string | null, has = true) => useJson<LinesFile>(doc && has ? asset.lines(id, doc) : null)
export const useTable = (id: ProjectId, doc: string | null) => useJson<TableFile>(doc ? asset.table(id, doc) : null)
/** The run's label index, or null while loading and without the backend. */
export const useLabels = (id: ProjectId) => useJson<LabelIndex>(API ? `${API}/api/projects/${encodeURIComponent(id)}/labels` : null)
const NO_OVERLAPS: Overlaps = {}
/** The pages that overlap that the run's result was built with, {} while loading and for a result built before it. */
export const useOverlaps = (id: ProjectId): Overlaps => useJson<Overlaps>(API ? asset.overlaps(id) : null) ?? NO_OVERLAPS
