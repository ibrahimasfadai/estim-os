/** Cached fetches for viewer assets (lines, tables). Each file is fetched once per session. */
import { useEffect, useState } from 'react'
import type { LinesFile, ProjectId, TableFile } from '../types/bundle'
import type { Guides, LabelIndex, Overlaps } from '../lib/marks'
import { API, api, asset, sessionMap } from '../projects'

const cache = sessionMap<string, Promise<unknown>>()
const done = sessionMap<string, unknown>()

/** The file at url, missing when the server has no such file (404), or null when the fetch fails, which the next call
 * asks for again. */
export function getJson<T>(url: string, missing: T | null = null): Promise<T | null> {
  if (!cache.has(url)) {
    const pending: Promise<T | null> = api(url).then((r) => (r.ok ? r.json() : r.status === 404 ? missing : Promise.reject(new Error(`${r.status}`))))
      .then((v) => { if (cache.get(url) === pending) done.set(url, v); return v }, () => { if (cache.get(url) === pending) cache.delete(url); return null })
    cache.set(url, pending)
  }
  return cache.get(url) as Promise<T | null>
}

export const loadLines = (id: ProjectId, doc: string) => getJson<LinesFile>(asset.lines(id, doc))

function useJson<T>(url: string | null, missing: T | null = null): T | null {
  const [v, setV] = useState<T | null>(() => (url ? ((done.get(url) as T) ?? null) : null))
  useEffect(() => {
    if (!url) { setV(null); return }
    if (done.has(url)) { setV(done.get(url) as T); return }
    let live = true
    setV(null)
    getJson<T>(url, missing).then((x) => { if (live) setV(x) })
    return () => { live = false }
  }, [url, missing])
  return v
}

/** Lines of a doc, or null while loading / when the doc has no text layer. */
export const useLines = (id: ProjectId, doc: string | null, has = true) => useJson<LinesFile>(doc && has ? asset.lines(id, doc) : null)
export const useTable = (id: ProjectId, doc: string | null) => useJson<TableFile>(doc ? asset.table(id, doc) : null)
/** The run's label index, or null while loading and without the backend. */
export const useLabels = (id: ProjectId) => useJson<LabelIndex>(API ? `${API}/api/projects/${encodeURIComponent(id)}/labels` : null)
const NO_OVERLAPS: Overlaps = {}
/** The pages that overlap that the run's result was built with: {} for a result built before the run wrote them, and
 * null while loading, when the fetch fails and without the backend. Code counts nothing until both it and the label
 * index are in, or it would count a place two overlapping sheets share twice. */
export const useOverlaps = (id: ProjectId) => useJson<Overlaps>(API ? asset.overlaps(id) : null, NO_OVERLAPS)
const NO_GUIDES: Guides = { counts: {}, posts: {} }
/** The guide counts of the run's result and the posts that rest on them: none for a result built before the run wrote
 * them, and null while loading, when the fetch fails and without the backend. */
export const useGuides = (id: ProjectId) => useJson<Guides>(API ? asset.guides(id) : null, NO_GUIDES)
