/**
 * With the backend (VITE_ESTIM_API), every estimator change goes to POST /api/projects/<id>/changes, one change per key
 * (api/README.md). A change waits in the outbox, kept in localStorage with the email of who made it, until the server
 * has stored it. The server stores each as made by the person logged in, so only that person's session sends it: one
 * browser may be used by two people in turn. The server keys changes by id, so a retry stores nothing twice.
 */
import { create } from 'zustand'
import { persist } from 'zustand/middleware'
import { API, api, runOf } from '../projects'
import { useMe } from '../app/me'
import type { ProjectId } from '../types/bundle'
import type { Missing, ProjState, Signoff } from './store'

/** ProjState field -> change kind in the backend's log. Other fields (pl, ex) stay in this browser. */
export const KINDS = {
  overrides: 'override', settings: 'settings', reviewed: 'reviewed', pageReviewed: 'pageReviewed',
  accepted: 'accepted', anbud: 'anbud', checklist: 'checklist', missing: 'missing', signoff: 'signoff', notes: 'note',
} as const
export type Synced = keyof typeof KINDS
export const SYNCED = Object.keys(KINDS) as Synced[]

type Part = { q?: number | null; t?: number | null }
export interface Edit { kind: (typeof KINDS)[Synced]; key: string; value: string | number | Part | Missing | Signoff | null }
export interface Change extends Edit { id: string; run_id: string }
/** by: the email of who made it. replaced: the server pinned another run before this change arrived (409); kept until
 * the estimator discards it. */
export interface Pending { slug: ProjectId; change: Change; by: string; replaced?: boolean }
/** The changes of the person logged in. */
export const mine = (outbox: Pending[], me = useMe.getState().me?.email): Pending[] => outbox.filter((x) => x.by === me)

/** One edit per key that differs between two states. A removed key is null. */
export function diff(prev: ProjState, next: ProjState): Edit[] {
  const out: Edit[] = []
  for (const f of SYNCED) {
    const a = (prev[f] ?? {}) as Record<string, Edit['value']>, b = (next[f] ?? {}) as Record<string, Edit['value']>
    for (const key of new Set([...Object.keys(a), ...Object.keys(b)])) {
      // by value: patch() hands over a deep copy, so an unchanged object is never the same object
      const value = f === 'overrides' ? overrideEdit(prev.overrides[key], next.overrides[key]) : JSON.stringify(a[key]) === JSON.stringify(b[key]) ? undefined : b[key] ?? null
      if (value !== undefined) out.push({ kind: KINDS[f], key, value })
    }
  }
  return out
}
/** undefined: unchanged. null: the override is gone. Else only the fields that changed, a removed field as null. */
function overrideEdit(x: ProjState['overrides'][string] | undefined, y: ProjState['overrides'][string] | undefined): Part | null | undefined {
  if (!y) return x ? null : undefined
  const part: Part = {}
  for (const k of ['q', 't'] as const) if (x?.[k] !== y[k]) part[k] = y[k] ?? null
  return Object.keys(part).length ? part : undefined
}

interface Sync {
  outbox: Pending[]
  /** The last send failed; the outbox is retried on a timer. */
  failing: boolean
  /** The server has stored a change from this page since it loaded. */
  saved: boolean
}
export const useSync = create<Sync>()(persist((): Sync => ({ outbox: [], failing: false, saved: false }), {
  name: 'estim:sync', version: 1, partialize: (s) => ({ outbox: s.outbox }),
}))

/** Queue the edits between two states of a project and send them. */
export function record(slug: ProjectId, prev: ProjState, next: ProjState) {
  const edits = diff(prev, next)
  if (!edits.length) return
  const run = runOf(slug), by = useMe.getState().me?.email
  if (!run) throw new Error(`no run for ${slug}: a project is edited before its bundle came from the backend`)
  if (!by) throw new Error(`${slug} is edited before the app knows who is logged in`)
  const add = edits.map((e): Pending => ({ slug, by, change: { id: crypto.randomUUID(), run_id: run, ...e } }))
  useSync.setState((s) => ({ outbox: [...s.outbox, ...add] }))
  void flush()
}

let sending: Promise<void> | null = null
let timer: ReturnType<typeof setTimeout> | undefined
let wait = 1000
/** Send the logged-in person's changes in order, one at a time, so the server's log keeps the order they were made in. */
export function flush(): Promise<void> {
  return (sending ??= send().finally(() => { sending = null }))
}
async function send() {
  clearTimeout(timer)
  for (;;) {
    const p = mine(useSync.getState().outbox).find((x) => !x.replaced)
    if (!p) break
    const id = p.change.id
    const status = await api(`${API}/api/projects/${encodeURIComponent(p.slug)}/changes`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ...p.change, by: p.by }),
    }).then((r) => r.status, () => 0)
    if (status === 410) {
      dropProject(p.slug)
    } else if (status === 200 || status === 201) {
      wait = 1000
      useSync.setState((s) => ({ failing: false, saved: true, outbox: s.outbox.filter((x) => x.change.id !== id) }))
    } else if (status === 409) {
      useSync.setState((s) => ({ outbox: s.outbox.map((x) => (x.change.id === id ? { ...x, replaced: true } : x)) }))
    } else {
      useSync.setState({ failing: true })
      timer = setTimeout(() => void flush(), wait)
      wait = Math.min(wait * 2, 8000)
      return
    }
  }
  useSync.setState({ failing: false })
}

/** Drop every change that waits for a removed project, whoever made it: the server answers 410 for it. */
export function dropProject(slug: ProjectId) {
  useSync.setState((s) => ({ outbox: s.outbox.filter((x) => x.slug !== slug) }))
}

/** Drop the person's changes made on a run the server no longer shows. Only they do this, from the status line. */
export function discardReplaced() {
  const me = useMe.getState().me?.email
  useSync.setState((s) => ({ outbox: s.outbox.filter((x) => !(x.replaced && x.by === me)) }))
}

/**
 * The project's state as the server has folded it, or null to keep this browser's copy:
 * the server is out of reach, or the person's changes of this project still wait to be sent.
 */
export async function serverState(slug: ProjectId): Promise<Pick<ProjState, Synced | 'by'> | null> {
  await flush()
  if (mine(useSync.getState().outbox).some((x) => x.slug === slug && !x.replaced)) return null
  try {
    const r = await api(`${API}/api/projects/${encodeURIComponent(slug)}/state`)
    if (!r.ok) return null
    const { state, by } = await r.json()
    return { ...Object.fromEntries(SYNCED.map((f) => [f, state?.[f] ?? {}])), by: by ?? {} } as Pick<ProjState, Synced | 'by'>
  } catch {
    return null
  }
}
