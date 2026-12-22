// Sök (map §20), from the header on every screen and ⌘K. It searches the open project, or on a screen without one
// the newest project of the list, and loads what it reads itself: a run this browser keeps gives its lines files, a
// private reading the quotes of its final citations and the server's figures.
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { useLocation, useNavigate } from 'react-router'
import { Search as SearchIcon } from 'lucide-react'
import type { LinesFile, ProjectBundle, ProjectId } from '../types/bundle'
import type { Review } from '../types/review'
import { api, isProjectId, loadBundle, loadManifest, runPath } from '../projects'
import { showPanel, useProj, useStore } from '../state/store'
import { useNamedBundle } from '../app/data'
import { doneRun, useReadingOf, useReadings } from '../app/readings'
import { useShellUi } from '../app/ui'
import { where } from '../app/nav'
import { computeCalc, reviewCalc } from '../lib/calc'
import { fmtH, fmtNum } from '../lib/format'
import { coverage, cut, linesCorpus, normQ, quotesCorpus, search, type Corpus, type Cut, type Results } from '../lib/search'
import { loadLines } from '../viewers/data'
import { LevelChip } from '../ui/LevelChip'
import { uncountedPost } from '../lib/truth'
import { StatusGlyph } from '../ui/StatusGlyph'
import { requestOpen } from './Kallpanel/bus'
import { underlagLink } from './underlag'
import { reviewed } from './context'

/** The project Sök searches: the open one once its result is there, on a screen without one the newest of the list,
 * else none, and then every word finds nothing (map §1.2: Sök opens on every screen). */
function useSearchTarget(): ProjectId | null {
  const w = where(useLocation().pathname)
  const added = useStore((s) => s.added)
  const loaded = useReadings((s) => s.loaded)
  const here = w.kind === 'project' && isProjectId(w.id) ? w.id : undefined
  const reading = useReadingOf(here)
  const done = useReadings((s) => (here ? doneRun(s, here) : undefined))
  if (!loaded) return null
  if (w.kind !== 'project') return added[0] ?? null
  return here && (done || !reading) ? here : null
}

export function SearchModal() {
  const open = useShellUi((s) => s.searchOpen)
  const pid = useSearchTarget()
  if (!open) return null
  return createPortal(<Dialog key={pid ?? '-'} pid={pid} />, document.body)
}

type Searched = { b: ProjectBundle; corpus: Corpus; review: Review | null }

/** What the search reads in one project: null while it loads, 'failed' when a part of it could not be fetched. */
function useSearched(pid: ProjectId | null, attempt: number): Searched | 'failed' | null {
  const run = useReadings((s) => (pid ? doneRun(s, pid) : undefined))
  const [found, setFound] = useState<Searched | 'failed' | null>(null)
  useEffect(() => {
    if (!pid) return
    let live = true
    setFound(null)
    const linesOf = async (d: string): Promise<LinesFile> => {
      const f = await loadLines(pid, d)
      if (!f) throw new Error(`no lines for ${d}`)
      return f
    }
    const text = async (b: ProjectBundle): Promise<Searched> => {
      if (run) {
        const r = await api(runPath(pid, run) + '/review', { signal: AbortSignal.timeout(15_000) })
        if (!r.ok) throw new Error(`${r.status}`)
        const review = (await r.json()) as Review
        return { b: reviewed(b, review), corpus: quotesCorpus(review.sources), review }
      }
      const m = await loadManifest(pid)
      const files: Record<string, LinesFile> = {}
      await Promise.all(Object.entries(m.docs).filter(([, d]) => d.lines).map(async ([d]) => { files[d] = await linesOf(d) }))
      return { b, corpus: linesCorpus(b, files), review: null }
    }
    loadBundle(pid).then(text).then((x) => { if (live) setFound(x) }, () => { if (live) setFound('failed') })
    return () => { live = false }
  }, [pid, run, attempt])
  const b = useNamedBundle(found && found !== 'failed' ? found.b : null)
  return found === 'failed' ? found : found && b ? { ...found, b } : null
}

type Row = { key: string; go: () => void }
const NONE: Results = { posts: [], lines: [], asks: [], nLines: 0, pages: 0, linked: 0 }

function Dialog({ pid }: { pid: ProjectId | null }) {
  const nav = useNavigate()
  const loc = useLocation()
  const close = () => useShellUi.getState().setSearch(false)
  const q = useShellUi((s) => s.query)
  const setQuery = useShellUi((s) => s.setQuery)
  // the row Enter opens: the one hovered or reached by the arrows, else the first text hit
  const [picked, setPicked] = useState<number | null>(null)
  const setQ = (v: string) => { setQuery(v); setPicked(null) }
  const input = useRef<HTMLInputElement>(null)
  const list = useRef<HTMLDivElement>(null)
  const [attempt, setAttempt] = useState(0)
  const got = useSearched(pid, attempt)
  const data = got === 'failed' ? null : got
  const st = useProj(pid ?? '')
  const b = data?.b ?? null

  useEffect(() => { input.current?.select() }, [])
  const calc = useMemo(() => (data ? (data.review ? reviewCalc(data.b, data.review) : computeCalc(data.b, st)) : null), [data, st])
  const tries = b?.search.suggest ?? []
  const res: Results | null = useMemo(() => (data ? search(data.b, q, data.corpus) : pid ? null : NONE), [data, q, pid])

  const go = (tab: string, sel: string) => { close(); showPanel(); nav(`/p/${pid}/${tab}?sel=${encodeURIComponent(sel)}`) }
  const rows: Row[] = []
  if (res) {
    res.posts.forEach((p) => rows.push({ key: `p:${p.nr}`, go: () => go('moment', `p:${p.nr}`) }))
    // a text hit opens its page in Underlag with a way back; on Underlag the Källpanel hands it to the open file
    res.lines.forEach((l, i) => rows.push({ key: `l:${i}`, go: () => {
      close()
      const hit = { d: l.d, p: l.p, q: l.q, line: l.line, endLine: l.endLine, r: l.boxes, label: 'Träff' }
      if (loc.pathname === `/p/${pid}/underlag`) requestOpen(hit, null)
      else nav(...underlagLink(pid!, data!.b, loc, hit, null))
    } }))
    // on a private reading Frågor och risker opens with the panel on the item (map §20); a run this browser keeps has
    // no such tab (app/nav.ts)
    res.asks.forEach((x) => rows.push({ key: x.sel, go: () => go(data?.review ? 'fragor' : x.sel.startsWith('k:') ? 'krav' : 'underlag', x.sel) }))
  }
  const idxOf = (key: string) => rows.findIndex((r) => r.key === key)
  const active = picked ?? Math.max(0, rows.findIndex((r) => r.key.startsWith('l:')))

  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === 'Escape') { e.preventDefault(); close() }
    else if (e.key === 'ArrowDown') { e.preventDefault(); setPicked(Math.min(rows.length - 1, active + 1)) }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setPicked(Math.max(0, active - 1)) }
    else if (e.key === 'Enter') { e.preventDefault(); rows[active]?.go() }
  }
  useEffect(() => {
    const el = list.current?.querySelector<HTMLElement>('[data-active="true"]')
    el?.scrollIntoView({ block: 'nearest' })
  }, [active])

  const short = (d: string) => b?.docs.find((x) => x.id === d)
  const qt = normQ(q)
  const empty = qt.length < 2
  const summary = res && !empty ? coverage(res, q) : null

  return (
    <div style={{ position: 'fixed', inset: 0, zIndex: 90, display: 'flex', justifyContent: 'center', alignItems: 'flex-start', padding: '9vh 16px 16px' }} onKeyDown={onKey}>
      <button className="b" onClick={close} aria-label="Stäng sökningen" tabIndex={-1} style={{ position: 'fixed', inset: 0, background: 'rgba(24,24,27,.34)', cursor: 'default', animation: 'fadeIn .14s ease both' }} />
      <div role="dialog" aria-modal="true" aria-label="Sök i underlaget" className="card" style={{ position: 'relative', width: 'min(780px, 100%)', maxHeight: '80vh', display: 'flex', flexDirection: 'column', overflow: 'hidden', boxShadow: 'var(--sh-pop)', animation: 'fadeIn .14s ease both' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '10px 18px', borderBottom: '1px solid var(--row)' }}>
          <SearchIcon size={18} strokeWidth={1.6} />
          <input ref={input} data-testid="search-input" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Sök i underlaget, kalkylen och frågorna" aria-label="Sök"
            style={{ flex: 1, minWidth: 0, border: 0, outline: 0, fontSize: 16, background: 'transparent', color: 'var(--ink)', height: 30 }} />
          <button className="b mono" onClick={close} style={{ fontSize: 11, border: '1px solid var(--head)', borderRadius: 6, padding: '2px 7px', color: 'var(--ink-2)' }}>Esc</button>
        </div>
        <div ref={list} data-testid="search-results" style={{ overflowY: 'auto', padding: '6px 8px 12px' }}>
          {got === 'failed' && (
            <p data-testid="search-failed" style={{ margin: 0, padding: '28px 16px', textAlign: 'center', fontSize: 14, color: 'var(--ink-2)' }}>
              Kalkylen kunde inte hämtas. <button className="b" onClick={() => setAttempt((n) => n + 1)} style={{ color: 'var(--ink)', textDecoration: 'underline', textUnderlineOffset: 3 }}>Försök igen</button>
            </p>
          )}
          {empty && tries.length > 0 && (
            <>
              <div className="lbl" style={{ padding: '12px 10px 8px' }}>Prova</div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, padding: '0 10px' }}>
                {tries.map((t) => (
                  <button key={t} className="b hov" onClick={() => { setQ(t); input.current?.focus() }} style={{ display: 'inline-flex', alignItems: 'center', height: 30, padding: '0 12px', borderRadius: 999, fontSize: 13.5, background: '#fff', boxShadow: 'inset 0 0 0 1px var(--head)' }}>{t}</button>
                ))}
              </div>
            </>
          )}
          {!empty && res && (
            <>
              {summary && <div data-testid="search-summary" className="num" style={{ margin: '8px 8px 4px', fontSize: 13.5, lineHeight: 1.5, borderRadius: 10, padding: '10px 12px', background: 'var(--chip)' }}>{summary}</div>}
              {res.posts.length > 0 && b && calc && <Lbl>Poster i kalkylen</Lbl>}
              {b && calc && res.posts.map((h) => {
                const p = b.posts.find((x) => x.nr === h.nr)!
                const pc = calc.posts[p.nr]
                const i = idxOf(`p:${p.nr}`)
                return (
                  <ResRow key={p.nr} active={i === active} onClick={rows[i].go} onHover={() => setPicked(i)}>
                    <span className="mono" style={tag}>{p.nr}</span>
                    <span className="ell" style={{ flex: 1, fontSize: 14 }}><Mark c={cut(p.name, qt)} /></span>
                    {!uncountedPost(p) && <LevelChip lvl={pc?.lvl ?? p.lvl} q={pc?.q} />}
                    <span className="num" style={{ fontSize: 13, color: 'var(--ink-2)', width: 84, textAlign: 'right' }}>{pc?.inTotal ? `${fmtH(pc.h)} h` : '–'}</span>
                  </ResRow>
                )
              })}
              {res.lines.length > 0 && <Lbl>I underlaget · {fmtNum(res.nLines)} {res.nLines === 1 ? 'träff' : 'träffar'}{res.nLines > res.lines.length ? `, visar ${res.lines.length}` : ''}</Lbl>}
              {res.lines.map((l, k) => {
                const d = short(l.d)
                const i = idxOf(`l:${k}`)
                const label = d ? (d.pages.length > 1 ? `${d.short} s. ${l.p}` : d.short) : l.d
                return (
                  <ResRow key={k} active={i === active} onClick={rows[i].go} onHover={() => setPicked(i)} grid>
                    <span className="mono ell" style={{ ...tag, justifySelf: 'start', maxWidth: 120 }} title={d?.name}>{label}</span>
                    <span style={{ fontSize: 13.5, lineHeight: 1.45, minWidth: 0 }}><Mark c={l.cut} /></span>
                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 7, fontSize: 12.5, color: 'var(--ink-2)', whiteSpace: 'nowrap' }}>
                      <StatusGlyph kind={l.linked ? 'check' : 'half'} />{l.linked ? 'I kalkylen' : 'Ingen koppling'}
                    </span>
                  </ResRow>
                )
              })}
              {res.asks.length > 0 && <Lbl>Frågor och risker</Lbl>}
              {res.asks.map((x) => {
                const i = idxOf(x.sel)
                return (
                  <ResRow key={x.sel} active={i === active} onClick={rows[i].go} onHover={() => setPicked(i)}>
                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 7, fontSize: 13, color: 'var(--ink-2)', whiteSpace: 'nowrap', flex: 'none' }}><StatusGlyph kind={x.glyph} />{x.tag}</span>
                    <span className="ell" style={{ flex: 1, fontSize: 14 }}><Mark c={x.cut} /></span>
                  </ResRow>
                )
              })}
            </>
          )}
        </div>
        <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, padding: '10px 18px', borderTop: '1px solid var(--row)', fontSize: 12.5, color: 'var(--ink-2)', flexWrap: 'wrap' }}>
          <span>Klicka på en träff för att öppna sidan med raden markerad.</span>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
            <span style={{ width: 8, height: 8, borderRadius: '50%', background: '#5E8A70' }} />Finns i kalkylen
            <span style={{ width: 8, height: 8, borderRadius: '50%', background: '#D6BFA0', marginLeft: 8 }} />Ingen koppling
          </span>
        </div>
      </div>
    </div>
  )
}

const tag: React.CSSProperties = { fontSize: 11.5, fontWeight: 500, color: 'var(--ink-2)', background: 'var(--chip)', borderRadius: 6, padding: '3px 7px', flex: 'none', whiteSpace: 'nowrap' }
const Lbl = ({ children }: { children: ReactNode }) => <div className="lbl" style={{ padding: '12px 10px 6px' }}>{children}</div>
const Mark = ({ c }: { c: Cut }) => <>{c.pre}{c.mid && <mark style={{ borderRadius: 3, padding: '1px 0' }}>{c.mid}</mark>}{c.post}</>

function ResRow({ active, onClick, onHover, grid, children }: { active: boolean; onClick: () => void; onHover: () => void; grid?: boolean; children: ReactNode }) {
  return (
    <button className="b" data-active={active} onClick={onClick} onMouseMove={onHover}
      style={{ ...(grid ? { display: 'grid', gridTemplateColumns: '120px minmax(0,1fr) auto' } : { display: 'flex' }), alignItems: 'center', gap: 12, width: '100%', padding: '9px 10px', borderRadius: 10, background: active ? 'var(--soft)' : undefined }}>
      {children}
    </button>
  )
}
