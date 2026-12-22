/**
 * Project context: bundle, manifest, symbol counts, calc and selection. Lead-owned contract;
 * agents read from it and ask the lead for changes.
 * Selection keys (URL ?sel=): p:<post nr> | s:<section k> | q:<question id> | r:<risk id> | t:<term id>
 *   | f:<flag id> | k:<krav id> | c:<check id> | row:<table id>:<row id> | sym:<doc>:<code> | prod:<id>
 */
import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { useSearchParams } from 'react-router'
import type { Manifest, ProjectBundle, ProjectId, Ref, SymFile } from '../types/bundle'
import type { CalcResult } from '../types/calc'
import type { Review } from '../types/review'
import { API, api, asset, loadBundle, loadManifest } from '../projects'
import { useNamedBundle } from '../app/data'
import type { FileCheck } from '../app/reading'
import { doneRun, refreshProjects, useReadings } from '../app/readings'
import { computeCalc, reviewCalc } from '../lib/calc'
import { nameDocs } from '../lib/docnames'
import { distinct } from '../lib/refs'
import { setOverride, showPanel, useProj, useStore, type ProjState } from '../state/store'
import { serverState } from '../state/sync'
import { loadLines } from '../viewers/data'
import { useReview } from './review'

export interface ProjectCtx {
  id: ProjectId
  b: ProjectBundle
  m: Manifest
  /** The file check the result was built with (b/files.json): null without the backend, or for a result built before it. */
  files: FileCheck[] | null
  st: ProjState
  calc: CalcResult
  sym: Record<string, SymFile>                 // loaded sym files by doc id
  symCounts: Record<string, Record<string, number>>
  doc: (id: string) => ProjectBundle['docs'][number] | undefined
  sel: string | null
  /** Picks a selection, or a source with none, and opens the Källpanel on it, also after its X. */
  select: (sel: string | null, ref?: Ref) => void
  /** Selects a section as a fold opens or closes in Moment, and leaves a closed Källpanel closed. */
  fold: (sel: string) => void
  /** The ref currently shown in the Källpanel (first ref of the selection unless one was chosen). */
  target: Ref | null
  openRef: (ref: Ref) => void
  /** A private reading's figures and decisions (project/review.ts), null on a run this browser keeps. */
  review: Review | null
  /** What the estimator can change: all of a run this browser keeps; a post's quantity of a private reading, and
   * nothing for a viewer. */
  edits: 'all' | 'quantity' | 'none'
  /** Saves a post's quantity: an override on a run this browser keeps, a correction on a private reading. */
  correct: (nr: string, quantity: number | null) => void
  reload: () => Promise<void>
  /** Settles once no quantity is being saved, with the figures the server answered last. */
  saved: () => Promise<Review | null>
}
export const ProjectContext = createContext<ProjectCtx | null>(null)
export const useProject = () => { const c = useContext(ProjectContext); if (!c) throw new Error('useProject outside ProjectProvider'); return c }

/** A field of the tender form by id. */
export const anbudField = (b: ProjectBundle, id: string) => b.anbud.sections.flatMap((s) => s.fields ?? []).find((f) => f.id === id)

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
    case 'anbf': { const f = anbudField(b, a); return f ? [f.src, f.columnSrc, f.valueSrc].filter((r): r is Ref => !!r) : [] }
    case 'row': return b.tables.find((t) => t.id === a)?.rows.find((r) => r.id === c)?.refs ?? []
    case 'sym': return [{ d: a, p: 1, sym: { codes: [c] } }]
    default: return []
  }
}

const citation = (r: Ref) => JSON.stringify([r.d, r.p, r.line, r.endLine, r.q])

/** A private reading's result as the screens read it: its purchases and checklist as the server calculated them, each
 * document's code in its prose as the document's name (lib/docnames.ts, against the codes its page text prints, which
 * the server sends in place of that text; with none known nothing is named), and every citation with the boxes of its
 * quote, found as the reader found them (pipeline/preview.py, final_sources). */
export function reviewed(b: ProjectBundle, review: Review): ProjectBundle {
  const boxes = new Map(review.sources.map((r) => [citation(r), r.boxes]))
  const box = (node: unknown): unknown => {
    if (Array.isArray(node)) return node.map(box)
    if (!node || typeof node !== 'object') return node
    const o = node as Record<string, unknown>
    if ('d' in o && 'p' in o && 'q' in o) { const r = boxes.get(citation(o as unknown as Ref)); return r ? { ...o, r } : o }
    return Object.fromEntries(Object.entries(o).map(([k, v]) => [k, k === 'cells' ? v : box(v)]))
  }
  const own = { ...b, products: review.products, checklist: review.checklist }
  return box(review.printed ? nameDocs(own, review.printed.join(' ')) : own) as ProjectBundle
}

/** The tender's page text, every line of every document, or null when a document's lines could not be read. */
async function tenderText(id: ProjectId, b: ProjectBundle, m: Manifest): Promise<string | null> {
  const files = await Promise.all(b.docs.map((d) => (!m.docs[d.id] ? null : m.docs[d.id].lines ? loadLines(id, d.id) : [])))
  return files.some((f) => !f) ? null : files.flatMap((f) => f!.flat().map((l) => l[4])).join('\n')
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
  const [sym, setSym] = useState<Record<string, SymFile>>({})
  const [params, setParams] = useSearchParams()
  const [chosen, setChosen] = useState<Ref | null>(null)
  const st = useProj(id)

  useEffect(() => {
    let live = true
    setB(null); setM(null); setFiles(null); setSym({}); setUnavailable(undefined)
    if (run) {
      // A private reading's figures are the server's (project/review.ts); reviewed() names its documents.
      Promise.all([loadBundle(id), loadManifest(id), api(asset.files(id)).then((r) => (r.ok ? (r.json() as Promise<FileCheck[]>) : null))])
        .then(([bb, mm, ff]) => { if (live) { setB(bb); setM(mm); setFiles(ff) } })
        .catch(() => { if (live) setUnavailable(id) })
      return () => { live = false }
    }
    const check = API ? api(asset.files(id)).then((r) => (r.ok ? (r.json() as Promise<FileCheck[]>) : null)).catch(() => null) : null
    // with the backend, the estimator's state is the server's (this browser's copy only while it is out of reach)
    Promise.all([loadBundle(id), loadManifest(id).catch(() => ({ id, docs: {} }) as Manifest), API ? serverState(id) : null, check]).then(async ([bb, mm, server, ff]) => {
      if (!live) return
      if (server) useStore.getState().setServer(id, server)
      // a pipeline result names each document by its code in prose; the screens, the copy and the export get its name
      const tender = API ? await tenderText(id, bb, mm) : null
      if (!live) return
      setB(tender == null ? bb : nameDocs(bb, tender)); setM(mm); setFiles(ff)
      const entries = await Promise.all(Object.entries(mm.docs).filter(([, d]) => d.sym).map(async ([doc]) => {
        try { return [doc, (await (await api(asset.sym(id, doc))).json()) as SymFile] as const } catch { return null }
      }))
      if (live) setSym(Object.fromEntries(entries.filter(Boolean) as (readonly [string, SymFile])[]))
    }).catch(() => { if (live) setUnavailable(id) })
    return () => { live = false }
  }, [id, run, attempt])

  const symCounts = useMemo(() => {
    const out: Record<string, Record<string, number>> = {}
    for (const [doc, f] of Object.entries(sym)) {
      const c: Record<string, number> = {}
      for (const bx of f.boxes) { const code = f.legend[bx[4]]?.code; if (code) c[code] = (c[code] ?? 0) + 1 }
      out[doc] = c
    }
    return out
  }, [sym])

  const sel = params.get('sel')
  const value = useMemo<ProjectCtx | null>(() => {
    if (!b || !m || (run && !review)) return null
    const calc = review ? reviewCalc(b, review) : computeCalc(b, st, symCounts)
    const first = refsOf(b, sel)[0] ?? null
    const pick = (s: string | null, ref?: Ref) => {
      setChosen(ref ?? null)
      setParams((p) => { const n = new URLSearchParams(p); if (s) n.set('sel', s); else n.delete('sel'); return n }, { replace: true })
    }
    return {
      id, b, m, files, st, calc, sym, symCounts,
      doc: (d) => b.docs.find((x) => x.id === d),
      sel,
      select: (s, ref) => { pick(s, ref); if (s || ref) showPanel() },
      fold: (s) => pick(s),
      target: chosen ?? first,
      openRef: (ref) => { setChosen(ref); showPanel() },
      review,
      edits: !review ? 'all' : review.role === 'viewer' ? 'none' : 'quantity',
      correct: review ? correct : (nr, q) => setOverride(id, nr, { q: q ?? undefined }),
      reload, saved,
    }
  }, [b, m, files, st, symCounts, sym, sel, chosen, id, setParams, run, review, correct, reload, saved])

  // D53 b: one grey line. Without a finished run the list may be out of date (an upload just sealed), so it is read
  // again first, or every retry asks for a result the shell does not know yet.
  const retry = () => {
    if (!run) return void refreshProjects().catch(() => {}).finally(() => setAttempt((n) => n + 1))
    setAttempt((n) => n + 1)
    void reload()
  }
  if (unavailable === id || (run && failed)) return (
    <p style={{ margin: 0, padding: '40px 28px', textAlign: 'center', fontSize: 14, color: 'var(--ink-2)' }}>
      Kalkylen kunde inte hämtas. <button className="b" onClick={retry}
        style={{ color: 'var(--ink)', textDecoration: 'underline', textUnderlineOffset: 3 }}>Försök igen</button>
    </p>
  )
  if (!value) return <>{fallback ?? null}</>
  return <ProjectContext.Provider value={value}>{children}</ProjectContext.Provider>
}
