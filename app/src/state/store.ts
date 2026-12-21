/**
 * With a backend only layout preferences persist. Project state belongs to this tab.
 * Other agents use these selectors/actions; they do not add top-level keys without U2.
 */
import { create } from 'zustand'
import { persist } from 'zustand/middleware'
import type { CheckItem, ProjectId } from '../types/bundle'
import { API, privateSession } from '../projects'
import { record, type Synced } from './sync'
import { useMe } from '../app/me'
import { useReadings } from '../app/readings'
import { toast } from '../export/download'

export interface ProjState {
  overrides: Record<string, { q?: number; t?: number }>   // per post nr (t = rate for % posts)
  settings: Record<string, number>                         // setting id -> value
  reviewed: Record<string, string>                         // section key -> ISO time
  pageReviewed: Record<string, string>                     // "doc:page" -> ISO time
  accepted: Record<string, string>                         // accepted Förslag: post nr or "doc:code" -> ISO
  anbud: Record<string, string>                            // anbud field id -> typed value
  checklist: Record<string, CheckItem['state']>
  missing?: Record<string, Missing>                        // report id -> what the estimator says is missing
  signoff?: Record<string, Signoff>                        // krav id -> the estimator's answer on that requirement row
  notes?: Record<string, string>                           // post nr -> the estimator's comment on the post
  pl?: boolean                                             // Inställningar: price list uploaded
  ex?: { xl?: boolean; conn?: Record<string, boolean>; sent?: Record<string, boolean> } // Exportera dialog
  by?: Partial<Record<string, Record<string, string>>>    // with the backend: field -> key -> email of who set it last
}
/** Something the estimator says the result misses, and the document and page it was reported from. */
export interface Missing { text: string; d?: string; p?: number }
/** "Stämmer": the lines that take the row cover it. "Stämmer inte": they do not, and text says what is missing. */
export type Signoff = { ok: true } | { ok: false; text: string }
export const emptyProj = (): ProjState => ({ overrides: {}, settings: {}, reviewed: {}, pageReviewed: {}, accepted: {}, anbud: {}, checklist: {}, missing: {}, signoff: {}, notes: {} })

interface Store {
  added: ProjectId[]                 // projects in the list, newest first
  proj: Partial<Record<ProjectId, ProjState>>
  ui: { sidebarCollapsed: boolean; panel: 'closed' | 'open' | 'wide'; split: number } // split 0: SPLIT_DEFAULT
  addProject(id: ProjectId): void
  removeProject(id: ProjectId): void
  patch(id: ProjectId, fn: (s: ProjState) => void): void
  /** The synced fields, and who set them, as the backend has them; pl and ex stay as they are here. Sends nothing. */
  setServer(id: ProjectId, st: Pick<ProjState, Synced | 'by'>): void
  setUi(p: Partial<Store['ui']>): void
  reset(): void
}

const initial = () => ({
  added: (API ? [] : ['ekorren', 'fageln']) as ProjectId[],
  proj: {} as Store['proj'],
  ui: { sidebarCollapsed: false, panel: 'open' as const, split: 0 },
})

const KEY = API ? 'estim:live' : 'estim:v1'
export const useStore = create<Store>()(persist((set, get) => ({
  ...initial(),
  addProject: (id) => set((s) => ({ added: [id, ...s.added.filter((x) => x !== id)] })),
  removeProject: (id) => set((s) => {
    const proj = { ...s.proj }
    delete proj[id]
    return { added: s.added.filter((x) => x !== id), proj }
  }),
  patch: (id, fn) => {
    if (privateSession() && !useReadings.getState().editable[id]) return toast('Du har bara läsbehörighet.')
    const prev = get().proj[id] ?? emptyProj()
    const cur: ProjState = structuredClone(prev)
    fn(cur)
    set((s) => ({ proj: { ...s.proj, [id]: cur } }))
    if (API) record(id, prev, cur)
  },
  setServer: (id, st) => set((s) => ({ proj: { ...s.proj, [id]: { ...emptyProj(), ...s.proj[id], ...st } } })),
  setUi: (p) => set((s) => ({ ui: { ...s.ui, ...p } })),
  reset: () => set(initial()),
}), {
  name: KEY,
  version: 2,
  partialize: (s) => API ? { ...initial(), ui: s.ui } : s,
  merge: (saved, current) => {
    const data = saved as Partial<Store> | undefined
    return API ? { ...current, ui: data?.ui ?? current.ui } : { ...current, ...data }
  },
  // version 1 stored the old default split, 0.55, as if it were chosen: start from the default again
  migrate: (s, v) => (v < 2 ? { ...(s as Store), ui: { ...(s as Store).ui, split: 0 } } : s) as Store,
}))

export const useProj = (id: ProjectId): ProjState => useStore((s) => s.proj[id]) ?? EMPTY
const EMPTY = emptyProj()

/** Forget what this browser holds of projects, as when no one is logged in. Changes that wait to be sent stay (sync.ts). */
export const forgetProjects = () => useStore.setState({ added: [], proj: {} })

/** Opens the Källpanel after its X. A wide panel stays wide. */
export function showPanel() { const { ui, setUi } = useStore.getState(); if (ui.panel === 'closed') setUi({ panel: 'open' }) }

/** Hidden reset: Ctrl+Alt+Shift+0 or ?reset=1. Clears state and goes home. */
export function installReset(go: (path: string) => void) {
  const doReset = () => { useStore.getState().reset(); localStorage.removeItem(KEY); go('/') }
  if (new URLSearchParams(location.search).get('reset') === '1') doReset()
  const onKey = (e: KeyboardEvent) => { if (e.ctrlKey && e.altKey && e.shiftKey && (e.key === '0' || e.code === 'Digit0')) { e.preventDefault(); doReset() } }
  window.addEventListener('keydown', onKey)
  return () => window.removeEventListener('keydown', onKey)
}

// ---- helpers (U2): thin wrappers over patch(), used by Moment, Översikt and Inställningar ----
const P = (id: ProjectId, fn: (s: ProjState) => void) => useStore.getState().patch(id, fn)
/** Set or clear part of a post override. Pass undefined to clear that part. */
export function setOverride(id: ProjectId, nr: string, part: { q?: number | undefined; t?: number | undefined }) {
  P(id, (s) => {
    const cur = { ...(s.overrides[nr] ?? {}) }
    for (const k of ['q', 't'] as const) if (k in part) { const v = part[k]; if (v == null || !Number.isFinite(v)) delete cur[k]; else cur[k] = v }
    if (cur.q == null && cur.t == null) delete s.overrides[nr]; else s.overrides[nr] = cur
  })
}
export const clearOverride = (id: ProjectId, nr: string) => P(id, (s) => { delete s.overrides[nr] })
/** Set a setting; undefined restores the bundle default. */
export const setSetting = (id: ProjectId, key: string, v: number | undefined) => P(id, (s) => { if (v == null || !Number.isFinite(v)) delete s.settings[key]; else s.settings[key] = v })
export const toggleReviewed = (id: ProjectId, k: string) => P(id, (s) => { if (s.reviewed[k]) delete s.reviewed[k]; else s.reviewed[k] = new Date().toISOString() })
/** Keep a report of something missing under a new id. */
export const reportMissing = (id: ProjectId, m: Missing) => P(id, (s) => { s.missing = { ...s.missing, [crypto.randomUUID()]: m } })
/** Note the person logged in as who set field's key last, as the backend will. */
function byMe(s: ProjState, field: 'signoff' | 'notes', key: string) {
  const me = useMe.getState().me
  if (me) s.by = { ...s.by, [field]: { ...s.by?.[field], [key]: me.email } }
}
/** Sign a requirement row off, or undo its sign-off with null. */
export const signOff = (id: ProjectId, krav: string, v: Signoff | null) => P(id, (s) => {
  s.signoff ??= {}
  if (v) s.signoff[krav] = v; else delete s.signoff[krav]
  byMe(s, 'signoff', krav)
})
/** Write the comment on a post, or remove it with null. */
export const setNote = (id: ProjectId, nr: string, text: string | null) => P(id, (s) => {
  s.notes ??= {}
  if ((s.notes[nr] ?? null) === text) return
  if (text) s.notes[nr] = text; else delete s.notes[nr]
  byMe(s, 'notes', nr)
})
