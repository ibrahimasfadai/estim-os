// Owner: U3. Global search over the open project (reference design 1308–1362, 2788–2812). Works inside or outside
// the ProjectProvider: it reads the project from the URL and loads the bundle itself.
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { useLocation, useNavigate } from 'react-router'
import { Search as SearchIcon } from 'lucide-react'
import type { LinesFile, Manifest, ProjectBundle, ProjectId } from '../types/bundle'
import { isProjectId, loadBundle, loadManifest } from '../projects'
import { useProj, useStore } from '../state/store'
import { computeCalc } from '../lib/calc'
import { fmtH, fmtNum } from '../lib/format'
import { search, type Cut, type Results } from '../lib/search'
import { loadLines } from '../viewers/data'
import { LevelChip } from '../ui/LevelChip'
import { StatusGlyph } from '../ui/StatusGlyph'
import { requestOpen } from './Kallpanel/bus'

const pidOf = (path: string): ProjectId | null => { const m = /^\/p\/([^/]+)/.exec(path); return m && isProjectId(m[1]) ? m[1] : null }

export function SearchModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const loc = useLocation()
  const pid = pidOf(loc.pathname)
  if (!open) return null
  return createPortal(<Dialog key={pid ?? '-'} pid={pid} onClose={onClose} />, document.body)
}

type Row = { key: string; go: () => void }

function Dialog({ pid, onClose }: { pid: ProjectId | null; onClose: () => void }) {
  const nav = useNavigate()
  const loc = useLocation()
  const [b, setB] = useState<ProjectBundle | null>(null)
  const [m, setM] = useState<Manifest | null>(null)
  const [lines, setLines] = useState<Record<string, LinesFile>>({})
  const [q, setQ] = useState('')
  const [active, setActive] = useState(0)
  const input = useRef<HTMLInputElement>(null)
  const list = useRef<HTMLDivElement>(null)
  const st = useProj(pid ?? 'kolven')

  useEffect(() => { input.current?.focus() }, [])
  useEffect(() => {
    if (!pid) return
    let live = true
    loadBundle(pid).then((x) => live && setB(x))
    loadManifest(pid).then((x) => live && setM(x)).catch(() => {})
    return () => { live = false }
  }, [pid])
  // fetch the text layer lazily, once per doc
  useEffect(() => {
    if (!pid || !m) return
    let live = true
    for (const [d, md] of Object.entries(m.docs)) {
      if (!md.lines) continue
      loadLines(pid, d).then((lf) => { if (live && lf) setLines((o) => (o[d] ? o : { ...o, [d]: lf })) })
    }
    return () => { live = false }
  }, [pid, m])

  const calc = useMemo(() => (b ? computeCalc(b, st) : null), [b, st])
  const res: Results | null = useMemo(() => (b ? search(b, q, lines) : null), [b, q, lines])
  useEffect(() => setActive(0), [q])

  const close = () => onClose()
  const ensurePanel = () => { if (useStore.getState().ui.panel === 'closed') useStore.getState().setUi({ panel: 'open' }) }
  const go = (tab: string, sel: string) => { close(); ensurePanel(); nav(`/p/${pid}/${tab}?sel=${encodeURIComponent(sel)}`) }

  const rows: Row[] = []
  if (res && b) {
    res.posts.forEach((p) => rows.push({ key: `p:${p.nr}`, go: () => go('moment', `p:${p.nr}`) }))
    res.lines.forEach((l, i) => rows.push({ key: `l:${i}`, go: () => { close(); ensurePanel(); const onTab = /^\/p\/[^/]+\/[^/]+/.test(loc.pathname); if (!onTab) nav(`/p/${pid}/underlag`); requestOpen({ d: l.d, p: l.p, r: [l.box], label: 'Träff' }, null) } }))
    res.qr.forEach((x) => rows.push({ key: `${x.kind}:${x.id}`, go: () => go(x.kind === 'q' ? 'fragor' : x.kind === 'r' ? 'risker' : 'underlag', `${x.kind}:${x.id}`) }))
  }
  const idxOf = (key: string) => rows.findIndex((r) => r.key === key)

  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === 'Escape') { e.preventDefault(); close() }
    else if (e.key === 'ArrowDown') { e.preventDefault(); setActive((a) => Math.min(rows.length - 1, a + 1)) }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setActive((a) => Math.max(0, a - 1)) }
    else if (e.key === 'Enter') { e.preventDefault(); rows[active]?.go() }
  }
  useEffect(() => {
    const el = list.current?.querySelector<HTMLElement>('[data-active="true"]')
    el?.scrollIntoView({ block: 'nearest' })
  }, [active])

  const short = (d: string) => b?.docs.find((x) => x.id === d)
  const qt = q.trim()
  const empty = qt.length < 2
  const unl = res ? res.pages - res.linked : 0
  const summary = !res ? '' : !res.nLines
    ? (res.posts.length || res.qr.length ? 'Ingen träff i underlagets text.' : 'Inga träffar. Prova ett annat ord.')
    : `”${qt}” finns på ${fmtNum(res.pages)} ${res.pages === 1 ? 'sida' : 'sidor'} i underlaget. ` + (unl ? `${fmtNum(res.linked)} av dem är kopplade till kalkylen. ${fmtNum(unl)} ${unl === 1 ? 'sida saknar' : 'sidor saknar'} koppling.` : 'Alla är kopplade till kalkylen.')

  return (
    <div style={{ position: 'fixed', inset: 0, zIndex: 90, display: 'flex', justifyContent: 'center', alignItems: 'flex-start', padding: '9vh 16px 16px' }} onKeyDown={onKey}>
      <button className="b" onClick={close} aria-label="Stäng sökningen" tabIndex={-1} style={{ position: 'fixed', inset: 0, background: 'rgba(24,24,27,.34)', cursor: 'default', animation: 'fadeIn .14s ease both' }} />
      <div role="dialog" aria-modal="true" aria-label="Sök i underlaget" className="card" style={{ position: 'relative', width: 'min(780px, 100%)', maxHeight: '80vh', display: 'flex', flexDirection: 'column', overflow: 'hidden', boxShadow: 'var(--sh-pop)', animation: 'fadeIn .14s ease both' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '14px 18px', borderBottom: '1px solid var(--row)' }}>
          <SearchIcon size={18} strokeWidth={1.6} />
          <input ref={input} data-testid="search-input" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Sök i underlaget, kalkylen och frågorna" aria-label="Sök"
            style={{ flex: 1, minWidth: 0, border: 0, outline: 0, fontSize: 16, background: 'transparent', color: 'var(--ink)', height: 30 }} />
          <button className="b mono" onClick={close} style={{ fontSize: 11, border: '1px solid var(--head)', borderRadius: 6, padding: '2px 7px', color: 'var(--ink-2)' }}>Esc</button>
        </div>
        <div ref={list} style={{ overflowY: 'auto', padding: '6px 8px 12px' }}>
          {!pid && <div style={{ padding: '18px 10px', fontSize: 14, color: 'var(--ink-2)' }}>Öppna ett projekt för att söka i dess underlag.</div>}
          {pid && empty && b && b.search.suggest.length > 0 && (
            <>
              <div className="lbl" style={{ padding: '14px 10px 8px' }}>Prova</div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, padding: '0 10px 6px' }}>
                {b.search.suggest.map((w) => (
                  <button key={w} className="b hov" onClick={() => { setQ(w); input.current?.focus() }} style={{ display: 'inline-flex', alignItems: 'center', height: 32, padding: '0 13px', borderRadius: 999, fontSize: 13.5, background: '#fff', boxShadow: 'inset 0 0 0 1px var(--head)' }}>{w}</button>
                ))}
              </div>
            </>
          )}
          {pid && !empty && res && b && calc && (
            <>
              <div style={{ margin: '8px 8px 4px', fontSize: 13.5, lineHeight: 1.5, borderRadius: 10, padding: '10px 12px', background: 'var(--chip)' }}>{summary}</div>
              {res.posts.length > 0 && <Lbl>Poster i kalkylen</Lbl>}
              {res.posts.map((h) => {
                const p = b.posts.find((x) => x.nr === h.nr)!
                const pc = calc.posts[p.nr]
                const i = idxOf(`p:${p.nr}`)
                return (
                  <ResRow key={p.nr} active={i === active} onClick={rows[i].go} onHover={() => setActive(i)}>
                    <span className="mono" style={tag}>{p.nr}</span>
                    <span className="ell" style={{ flex: 1, fontSize: 14 }}><Mark c={h.cut} /></span>
                    <LevelChip lvl={pc?.lvl ?? p.lvl} />
                    <span className="num" style={{ fontSize: 13, color: 'var(--ink-2)', width: 84, textAlign: 'right' }}>{pc?.inTotal ? `${fmtH(pc.h)} h` : 'utanför'}</span>
                  </ResRow>
                )
              })}
              {res.lines.length > 0 && <Lbl>I underlaget · {fmtNum(res.nLines)} {res.nLines === 1 ? 'träff' : 'träffar'}{res.nLines > res.lines.length ? `, visar ${res.lines.length}` : ''}</Lbl>}
              {res.lines.map((l, k) => {
                const d = short(l.d)
                const i = idxOf(`l:${k}`)
                const label = d ? (d.pages.length > 1 ? `${d.short} s. ${l.p}` : d.short) : l.d
                return (
                  <ResRow key={k} active={i === active} onClick={rows[i].go} onHover={() => setActive(i)} grid>
                    <span className="mono ell" style={{ ...tag, justifySelf: 'start', maxWidth: 120 }} title={d?.name}>{label}</span>
                    <span style={{ fontSize: 13.5, lineHeight: 1.45, minWidth: 0 }}><Mark c={l.cut} /></span>
                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 7, fontSize: 12.5, color: 'var(--ink-2)', whiteSpace: 'nowrap' }}>
                      <span style={{ width: 8, height: 8, borderRadius: '50%', background: l.link === 'post' ? '#5E8A70' : l.link === 'other' ? '#B4CBBC' : '#D6BFA0' }} />
                      {l.link === 'post' ? 'I kalkylen' : l.link === 'other' ? 'Fråga eller krav' : 'Ingen koppling'}
                    </span>
                  </ResRow>
                )
              })}
              {res.qr.length > 0 && <Lbl>Frågor, risker och noteringar</Lbl>}
              {res.qr.map((x) => {
                const i = idxOf(`${x.kind}:${x.id}`)
                return (
                  <ResRow key={x.kind + x.id} active={i === active} onClick={rows[i].go} onHover={() => setActive(i)}>
                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 7, fontSize: 13, color: 'var(--ink-2)', whiteSpace: 'nowrap', width: 92, flex: 'none' }}><StatusGlyph kind={x.kind === 'q' ? 'half' : x.kind === 'r' ? 'x' : 'ring'} />{x.tag}</span>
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
