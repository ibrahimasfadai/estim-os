/**
 * Project context: bundle, manifest, calc and selection. Lead-owned contract;
 * agents read from it and ask the lead for changes.
 * Selection keys (URL ?sel=): p:<post nr> | s:<section k> | q:<question id> | r:<risk id> | t:<term id>
 *   | f:<flag id> | k:<krav id> | c:<check id> | row:<table id>:<row id> | prod:<id>
 */
import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { useSearchParams } from 'react-router'
import type { Manifest, ProjectBundle, ProjectId, Ref } from '../types/bundle'
import type { CalcResult } from '../types/calc'
import type { Review } from '../types/review'
import { api, asset, loadBundle, loadManifest } from '../projects'
import { useNamedBundle } from '../app/data'
import type { FileCheck } from '../app/reading'
import { doneRun, refreshProjects, useReadings } from '../app/readings'
import { reviewCalc } from '../lib/calc'
import { distinct } from '../lib/refs'
import { showPanel } from '../state/store'
import { useReview } from './review'

export interface ProjectCtx {
  id: ProjectId
  b: ProjectBundle
  m: Manifest
  /** The file check the result was built with (b/files.json): null for a result built before it. */
  files: FileCheck[] | null
  calc: CalcResult
  doc: (id: string) => ProjectBundle['docs'][number] | undefined
  sel: string | null
  /** Picks a selection, or a source with none, and opens the Källpanel on it, also after its X. */
  select: (sel: string | null, ref?: Ref) => void
  /** Selects a section as a fold opens or closes in Moment, and leaves a closed Källpanel closed. */
  fold: (sel: string) => void
  /** The ref currently shown in the Källpanel (first ref of the selection unless one was chosen). */
  target: Ref | null
  openRef: (ref: Ref) => void
  /** The reading's figures and decisions (project/review.ts). */
  review: Review
  /** Whether the person may change a post's quantity: everyone but a viewer. */
  edits: boolean
  /** Saves a post's quantity as a correction. */
  correct: (nr: string, quantity: number | null) => void
  reload: () => Promise<void>
  /** Settles once no quantity is being saved, with the figures the server answered last. */
  saved: () => Promise<Review | null>
}
export const ProjectContext = createContext<ProjectCtx | null>(null)
export const useProject = () => { const c = useContext(ProjectContext); if (!c) throw new Error('useProject outside ProjectProvider'); return c }

/** The sources of a selection key, each once, in display order. */
export function refsOf(b: ProjectBundle, sel: string | null): Ref[] {
  return distinct(allRefsOf(b, sel))
}

function allRefsOf(b: ProjectBundle, sel: string | null): Ref[] {
  if (!sel) return []
  const [kind, a, c] = sel.split(':')
  switch (kind) {
    case 'p': { const p = b.posts.find((x) => x.nr === a); return p ? [...(p.qtyRefs ?? []), ...p.refs] : [] }
    case 's': return b.posts.filter((x) => x.sec === a).flatMap((x) => [...(x.qtyRefs ?? []), ...x.refs])
    case 'f': return b.flags.find((x) => x.id === a)?.refs ?? []
    case 'k': return b.krav.find((x) => x.id === a)?.refs ?? []
    case 'c': return b.checklist.find((x) => x.id === a)?.refs ?? []
    case 'prod': return b.products.find((x) => x.id === a)?.refs ?? []
    case 'row': return b.tables.find((t) => t.id === a)?.rows.find((r) => r.id === c)?.refs ?? []
    default: return []
  }
}

const citation = (r: Ref) => JSON.stringify([r.d, r.p, r.line, r.endLine, r.q])

/** A private reading's result as the screens read it: its purchases and checklist as the server calculated them, with
 * its documents named as the server names them for the screens and both files (api/review.py, named), and every
 * citation with the boxes of its quote, found as the reader found them (pipeline/preview.py, final_sources). */
export function reviewed(b: ProjectBundle, review: Review): ProjectBundle {
  const boxes = new Map(review.sources.map((r) => [citation(r), r.boxes]))
  const box = (node: unknown): unknown => {
    if (Array.isArray(node)) return node.map(box)
    if (!node || typeof node !== 'object') return node
    const o = node as Record<string, unknown>
    if ('d' in o && 'p' in o && 'q' in o) { const r = boxes.get(citation(o as unknown as Ref)); return r ? { ...o, r } : o }
    return Object.fromEntries(Object.entries(o).map(([k, v]) => [k, k === 'cells' ? v : box(v)]))
  }
  return box({ ...b, products: review.products, checklist: review.checklist }) as ProjectBundle
}

export function ProjectProvider({ id, children, fallback }: { id: ProjectId; children: ReactNode; fallback?: ReactNode }) {
  const [result, setB] = useState<ProjectBundle | null>(null)
  const named = useNamedBundle(result)
  const run = useReadings((s) => doneRun(s, id))
  const { review, failed, reload, correct, saved } = useReview(id, run)
  const b = useMemo(() => (named && review ? reviewed(named, review) : named), [named, review])
  const [unavailable, setUnavailable] = useState<ProjectId>()
  const [attempt, setAttempt] = useState(0)
  const [m, setM] = useState<Manifest | null>(null)
  const [files, setFiles] = useState<FileCheck[] | null>(null)
  const [params, setParams] = useSearchParams()
  const [chosen, setChosen] = useState<Ref | null>(null)

  useEffect(() => {
    let live = true
    setB(null); setM(null); setFiles(null); setUnavailable(undefined)
    // The figures and the documents' names are the server's (project/review.ts, reviewed()).
    Promise.all([loadBundle(id), loadManifest(id), api(asset.files(id)).then((r) => (r.ok ? (r.json() as Promise<FileCheck[]>) : null))])
      .then(([bb, mm, ff]) => { if (live) { setB(bb); setM(mm); setFiles(ff) } })
      .catch(() => { if (live) setUnavailable(id) })
    return () => { live = false }
  }, [id, run, attempt])

  const sel = params.get('sel')
  const value = useMemo<ProjectCtx | null>(() => {
    if (!b || !m || !review) return null
    const first = refsOf(b, sel)[0] ?? null
    const pick = (s: string | null, ref?: Ref) => {
      setChosen(ref ?? null)
      setParams((p) => { const n = new URLSearchParams(p); if (s) n.set('sel', s); else n.delete('sel'); return n }, { replace: true })
    }
    return {
      id, b, m, files, calc: reviewCalc(b, review),
      doc: (d) => b.docs.find((x) => x.id === d),
      sel,
      select: (s, ref) => { pick(s, ref); if (s || ref) showPanel() },
      fold: (s) => pick(s),
      target: chosen ?? first,
      openRef: (ref) => { setChosen(ref); showPanel() },
      review,
      edits: review.role !== 'viewer',
      correct, reload, saved,
    }
  }, [b, m, files, sel, chosen, id, setParams, review, correct, reload, saved])

  // D53 b: one grey line. Without a finished run the list may be out of date (an upload just sealed), so it is read
  // again first, or every retry asks for a result the shell does not know yet.
  const retry = () => {
    if (!run) return void refreshProjects().catch(() => {}).finally(() => setAttempt((n) => n + 1))
    setAttempt((n) => n + 1)
    void reload()
  }
  if (unavailable === id || failed || (named && !run)) return (
    <p style={{ margin: 0, padding: '40px 28px', textAlign: 'center', fontSize: 14, color: 'var(--ink-2)' }}>
      Kalkylen kunde inte hämtas. <button className="b" onClick={retry}
        style={{ color: 'var(--ink)', textDecoration: 'underline', textUnderlineOffset: 3 }}>Försök igen</button>
    </p>
  )
  if (!value) return <>{fallback ?? null}</>
  return <ProjectContext.Provider value={value}>{children}</ProjectContext.Provider>
}
