// Owner: U1. Bundle loading hooks for the shell, list and reading screens (outside ProjectProvider).
import { useEffect, useMemo, useState } from 'react'
import type { ProjectBundle, ProjectId, SymFile } from '../types/bundle'
import type { CalcResult } from '../types/calc'
import { api, asset, isProjectId, loadBundle, loadManifest, sessionMap } from '../projects'
import { computeCalc } from '../lib/calc'
import { emptyProj, type ProjState } from '../state/store'
import { useReadings } from './readings'

const done = sessionMap<ProjectId, ProjectBundle>()

/** A bundle can arrive before the list supplies its upload name. Cache only the original bundle.
 * Derive the display name again when the list arrives, including for the deletion confirmation. */
export function namedBundle(b: ProjectBundle, name?: string): ProjectBundle {
  if (b.meta.name?.trim()) return b
  return { ...b, meta: { ...b.meta, name: name?.trim() || b.meta.id } }
}

export function useNamedBundle(b: ProjectBundle | null): ProjectBundle | null {
  const name = useReadings((s) => b ? s.names[b.meta.id] : undefined)
  return useMemo(() => b && namedBundle(b, name), [b, name])
}

export function useBundle(id: string | null | undefined): ProjectBundle | null {
  const pid = isProjectId(id ?? undefined) ? (id as ProjectId) : null
  const [b, setB] = useState<ProjectBundle | null>(pid ? done.get(pid) ?? null : null)
  useEffect(() => {
    if (!pid) { setB(null); return }
    let live = true
    const hit = done.get(pid)
    if (hit) { setB(hit); return }
    setB(null)
    loadBundle(pid).then((x) => { if (live) { done.set(pid, x); setB(x) } }).catch(() => {})
    return () => { live = false }
  }, [pid])
  return useNamedBundle(b)
}

export function useBundles(ids: ProjectId[]): Partial<Record<ProjectId, ProjectBundle>> {
  const key = ids.join(',')
  const [m, setM] = useState<Partial<Record<ProjectId, ProjectBundle>>>(() => Object.fromEntries(ids.filter((i) => done.has(i)).map((i) => [i, done.get(i)!])))
  useEffect(() => {
    let live = true
    for (const id of ids) {
      if (done.has(id)) { setM((s) => (s[id] ? s : { ...s, [id]: done.get(id)! })); continue }
      loadBundle(id).then((x) => { if (live) { done.set(id, x); setM((s) => ({ ...s, [id]: x })) } }).catch(() => {})
    }
    return () => { live = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key])
  const names = useReadings((s) => s.names)
  return useMemo(() => Object.fromEntries(Object.entries(m).map(([id, b]) => [id, b && namedBundle(b, names[id])])), [m, names])
}

/** Symbol counts per doc, same as the ProjectProvider computes, so list hours equal Översikt. */
const symCache = sessionMap<ProjectId, Promise<Record<string, Record<string, number>>>>()
export function loadSymCounts(id: ProjectId) {
  if (!symCache.has(id)) {
    symCache.set(id, loadManifest(id).then(async (m) => {
      const out: Record<string, Record<string, number>> = {}
      await Promise.all(Object.entries(m.docs ?? {}).filter(([, d]) => d.sym).map(async ([doc]) => {
        try {
          const f = (await (await api(asset.sym(id, doc))).json()) as SymFile
          const c: Record<string, number> = {}
          for (const bx of f.boxes) { const code = f.legend[bx[4]]?.code; if (code) c[code] = (c[code] ?? 0) + 1 }
          out[doc] = c
        } catch { /* sheet without symbols */ }
      }))
      return out
    }).catch(() => ({})))
  }
  return symCache.get(id)!
}

export function useSymCounts(ids: ProjectId[]) {
  const key = ids.join(',')
  const [m, setM] = useState<Partial<Record<ProjectId, Record<string, Record<string, number>>>>>({})
  useEffect(() => {
    let live = true
    for (const id of ids) loadSymCounts(id).then((c) => { if (live) setM((s) => ({ ...s, [id]: c })) })
    return () => { live = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key])
  return m
}

export function calcOf(b: ProjectBundle, st: ProjState | undefined, sym: Record<string, Record<string, number>> | undefined): CalcResult | null {
  try { return computeCalc(b, st ?? emptyProj(), sym ?? {}) } catch { return null }
}
