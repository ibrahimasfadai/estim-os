// Owner: U2. Moment = "Vad ska göras" (Main.dc.html tabKalk 563–644).
import { assumedPosts, assumedTitle, leftOutNote, origin, sectionUnknown, tSource } from '../../lib/truth'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router'
import { useReturned } from '../underlag'
import { sessionMap } from '../../projects'
import { Search } from 'lucide-react'
import { useProject } from '../context'
import type { Lvl, Post, ProjectId } from '../../types/bundle'
import { fmtH, plural } from '../../lib/format'
import { toggleReviewed } from '../../state/store'
import { StatusGlyph } from '../../ui/StatusGlyph'
import { PostRow, gridRow } from './parts/mo-row'
import { ONLY_ASSUMED, fmtH1, revWhen } from './parts/ov-shared'
import { MoRooms, roomTable } from './parts/mo-rooms'

// open sections survive tab switches (not reloads)
const openMem = sessionMap<ProjectId, Set<string>>()
/** The search and the view last used, which the way back from Underlag shows again (§7.5). */
const viewMem = sessionMap<ProjectId, { q: string; view: 'sec' | 'room' }>()

type G = Parameters<typeof StatusGlyph>[0]['kind']
const LEGEND: [G, string, Lvl][] = [
  ['check', 'Står i underlaget', 'B'],
  ['check-light', 'Räknat ur ritning', 'R'],
  ['half', 'Inte i underlaget', 'A'],
]
const LEG_SM: [G, string, Lvl] = ['x', 'Saknar mängd', 'SM']
const LEG_SP: [G, string, Lvl] = ['ring', 'Förslag', 'SP']

function MiniBar({ ps, calc }: { ps: Post[]; calc: ReturnType<typeof useProject>['calc'] }) {
  const c = { B: 0, RI: 0, A: 0, S: 0 }
  for (const p of ps) { const l = calc.posts[p.nr]?.lvl; if (l === 'B') c.B++; else if (l === 'R' || l === 'I' || l === 'SC') c.RI++; else if (l === 'SM') c.S++; else c.A++ }
  const w = (n: number, col: string) => (n ? <span style={{ flex: n, background: col }} /> : null)
  return (
    <span style={{ display: 'flex', width: 72, height: 6, borderRadius: 999, overflow: 'hidden', gap: 1, flex: 'none', background: 'rgba(0,0,0,.05)' }}>
      {w(c.B, 'rgba(23,22,43,.6)')}{w(c.RI, 'rgba(23,22,43,.28)')}{w(c.A, '#D6BFA0')}{w(c.S, '#B9705F')}
    </span>
  )
}

export default function Moment() {
  const { id, b, calc, st, sel, fold, edits } = useProject()
  const kept = useReturned() ? viewMem.get(id) : undefined
  const [q, setQ] = useState(() => kept?.q ?? '')
  const [params, setParams] = useSearchParams()
  const onlyAssumed = params.get(ONLY_ASSUMED[0]) === ONLY_ASSUMED[1]
  const assumed = useMemo(() => new Set(assumedPosts(b, calc)), [b, calc])
  const showAssumed = (on: boolean) => setParams((ps) => { const n = new URLSearchParams(ps); if (on) n.set(...ONLY_ASSUMED); else n.delete(ONLY_ASSUMED[0]); return n })
  const rumT = roomTable(b.tables)
  const legend = [...LEGEND, LEG_SM, ...(Object.values(calc.posts).some((c) => c.lvl === 'SP') ? [LEG_SP] : [])].map(([g, l, lvl]) => [g, origin(lvl)?.label ?? l] as const)
  const leftOut = leftOutNote(b, calc)
  const [view, setView] = useState<'sec' | 'room'>(() => kept?.view ?? 'sec')
  useEffect(() => { viewMem.set(id, { q, view }) }, [id, q, view])
  const byRoom = !!rumT && view === 'room'
  const selNr = sel?.startsWith('p:') ? sel.slice(2) : null
  const selSec = sel?.startsWith('s:') ? sel.slice(2) : null
  const selPost = selNr ? b.posts.find((p) => p.nr === selNr) : undefined

  const sections = useMemo(() => b.sections.map((s) => ({ ...s, ps: b.posts.filter((p) => p.sec === s.k && !p.outside) })).filter((s) => s.ps.length), [b])
  const options = useMemo(() => b.posts.filter((p) => p.outside), [b])

  const [open, setOpen] = useState<Set<string>>(() => {
    const mem = openMem.get(id)
    const s = new Set(mem ?? [])
    if (!mem) { const big = [...calc.sections].sort((a, c) => c.h - a.h)[0]; if (big) s.add(big.k) }
    return s
  })
  useEffect(() => { openMem.set(id, open) }, [id, open])
  // the selected post or section is always open
  useEffect(() => {
    const k = selPost && !selPost.outside ? selPost.sec : selSec
    if (k && !open.has(k)) setOpen((o) => new Set(o).add(k))
  }, [selPost, selSec])

  // bring the selected row into view when the selection comes from elsewhere (Källpanel, Översikt)
  const root = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!sel) return
    const q = selNr ? `[data-testid="post-${CSS.escape(selNr)}"]` : selSec ? `[data-testid="sec-${CSS.escape(selSec)}"]` : null
    if (!q) return
    const t = setTimeout(() => {
      const el = root.current?.querySelector<HTMLElement>(q)
      if (!el) return
      const r = el.getBoundingClientRect()
      if (r.top < 70 || r.bottom > window.innerHeight - 40) el.scrollIntoView({ block: 'center', behavior: 'smooth' })
    }, 60)
    return () => clearTimeout(t)
  }, [sel])

  const qq = q.trim().toLowerCase()
  const match = (p: Post) => (!onlyAssumed || assumed.has(p.nr)) && (!qq || `${p.nr} ${p.name} ${p.note ?? ''} ${p.ingar ?? ''}`.toLowerCase().includes(qq))
  const filtering = !!qq || onlyAssumed
  const allOpen = sections.every((s) => open.has(s.k))
  const toggleSec = (k: string) => {
    const willOpen = !open.has(k)
    setOpen((o) => { const n = new Set(o); if (n.has(k)) n.delete(k); else n.add(k); return n })
    if (willOpen || selSec !== k) fold('s:' + k)
  }
  const visible = sections.map((s) => ({ ...s, rows: s.ps.filter(match) })).filter((s) => !filtering || s.rows.length)
  const optVisible = options.filter(match)
  const optH = options.reduce((a, p) => a + (calc.posts[p.nr]?.hRaw ?? 0), 0)

  return (
    <main ref={root} style={{ padding: '22px 28px 64px', minWidth: 0 }}>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'center', justifyContent: 'flex-end', marginBottom: 14 }}>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <label style={{ display: 'flex', alignItems: 'center', gap: 8, height: 38, padding: '0 14px', borderRadius: 999, background: 'var(--chip)', color: 'var(--ink-2)' }}>
            <Search size={15} strokeWidth={1.6} />
            <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Sök post" aria-label="Sök post" data-testid="mo-search" style={{ border: 0, outline: 0, fontSize: 14, width: 150, background: 'transparent', color: 'var(--ink)' }} />
          </label>
          {!byRoom && (assumed.size > 0 || onlyAssumed) && (
            <button className="btn" data-testid="mo-assumed" aria-pressed={onlyAssumed} onClick={() => showAssumed(!onlyAssumed)}
              style={{ height: 38, background: onlyAssumed ? 'var(--ink)' : undefined, color: onlyAssumed ? '#fff' : undefined }}>
              <StatusGlyph kind="half" />{assumedTitle()} <span className="num">{assumed.size}</span>
            </button>
          )}
          {rumT && (
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 2, padding: 3, height: 38, boxSizing: 'border-box', borderRadius: 999, background: 'var(--chip)' }}>
              {([['sec', 'Per moment'], ['room', 'Per rum']] as const).map(([k, l]) => (
                <button key={k} className="b" data-testid={`mo-view-${k}`} aria-pressed={view === k} onClick={() => setView(k)}
                  style={{ height: 32, padding: '0 14px', borderRadius: 999, fontSize: 13.5, color: view === k ? 'var(--ink)' : 'var(--ink-2)', background: view === k ? '#fff' : undefined, boxShadow: view === k ? '0 1px 2px rgba(0,0,0,.06)' : undefined }}>{l}</button>
              ))}
            </span>
          )}
          {!byRoom && <button className="btn" style={{ height: 38 }} onClick={() => setOpen(allOpen ? new Set() : new Set(sections.map((s) => s.k)))}>{allOpen ? 'Fäll ihop alla' : 'Fäll ut alla'}</button>}
        </div>
      </div>

      <div className="card" style={{ display: 'grid', gridTemplateColumns: `repeat(${legend.length},minmax(0,1fr)) auto`, margin: '0 0 12px', padding: '2px 4px', alignItems: 'center' }}>
        {legend.map(([g, l]) => (
          <div key={l} style={{ display: 'flex', alignItems: 'center', gap: 8, minWidth: 0, padding: '11px 14px', fontSize: 13.5, fontWeight: 500, whiteSpace: 'nowrap' }}>
            <span style={{ display: 'inline-flex', width: 12, justifyContent: 'center' }}><StatusGlyph kind={g} /></span>{l}
          </div>
        ))}
        <div style={{ padding: '9px 14px', borderLeft: '1px solid var(--head)', fontSize: 12.5, lineHeight: 1.35 }}>
          <span style={{ display: 'block', fontWeight: 500 }}>Tid per enhet</span>
          <span style={{ display: 'block', color: 'var(--ink-2)' }}>{tSource()}</span>
        </div>
      </div>

      {byRoom && rumT && <MoRooms t={rumT} />}

      {!byRoom && <>
      <div className="card" style={{ overflow: 'hidden' }}>
        <div style={gridRow({ padding: '10px 16px', fontSize: 12.5, color: 'var(--ink-2)', borderBottom: '1px solid var(--head)', alignItems: 'center' })}>
          <span>Nr</span><span>Post och källa</span><span style={{ textAlign: 'right' }}>Mängd</span><span style={{ textAlign: 'right' }}>Timmar</span><span style={{ paddingLeft: 6 }}>Säkerhet</span>
        </div>

        {visible.map((s) => {
          const isOpen = filtering ? true : open.has(s.k)
          const sc = calc.sections.find((x) => x.k === s.k)
          const revd = st.reviewed[s.k]
          const on = selSec === s.k
          return (
            <div key={s.k}>
              <button className="b hov" data-testid={`sec-${s.k}`} aria-expanded={isOpen} onClick={() => toggleSec(s.k)}
                style={{ ...gridRow({ padding: '12px 16px', alignItems: 'center', borderBottom: '1px solid var(--head)' }), background: on ? 'var(--soft)' : 'var(--sechead)', boxShadow: on ? 'inset 3px 0 0 var(--ink)' : undefined }}>
                <span style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#5F5E6B" strokeWidth="2" aria-hidden style={{ transition: 'transform .15s', transform: `rotate(${isOpen ? 90 : 0}deg)`, flex: 'none' }}><path d="M9 6l6 6-6 6" /></svg>
                  <span className="mono" style={{ fontSize: 13, fontWeight: 500 }}>{s.k}</span>
                </span>
                <span style={{ gridColumn: 'span 2', minWidth: 0, display: 'flex', flexDirection: 'column', gap: 5 }}>
                  <span className="ell" style={{ fontSize: 14, fontWeight: 500 }}>{s.name}</span>
                  <span style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                    <span className="num" style={{ fontSize: 12.5, color: 'var(--ink-2)', flex: 'none' }}>{filtering ? `${s.rows.length} av ` : ''}{plural(s.ps.length, 'post', 'poster')}</span>
                    {revd && <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5, height: 20, padding: '0 8px', borderRadius: 999, background: 'var(--ink)', color: '#fff', fontSize: 11.5, flex: 'none' }}><svg width="10" height="10" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d="M5 12l5 5 9-10" /></svg>Granskat</span>}
                    <MiniBar ps={s.ps} calc={calc} />
                  </span>
                </span>
                <span className="num" style={{ textAlign: 'right', fontSize: 14, fontWeight: 500 }}>{sectionUnknown(s.ps, calc) ? '–' : `${fmtH(sc?.h ?? 0)} h`}</span>
                <span />
              </button>
              {isOpen && (
                <>
                  {s.rows.map((p) => <PostRow key={p.nr} p={p} selected={selNr === p.nr} />)}
                  {!filtering && edits === 'all' && (
                    <div style={{ display: 'flex', justifyContent: 'flex-end', padding: '12px 16px', borderBottom: '1px solid var(--head)', background: 'var(--sechead)' }}>
                      <button className="b" data-testid={`review-${s.k}`} aria-pressed={!!revd} onClick={() => toggleReviewed(id, s.k)}
                        style={{ display: 'inline-flex', alignItems: 'center', gap: 10, minHeight: 40, padding: '0 18px 0 12px', borderRadius: 999, background: '#fff', boxShadow: 'inset 0 0 0 1px var(--ring)' }}>
                        <span style={{ width: 20, height: 20, borderRadius: '50%', boxShadow: 'inset 0 0 0 1.5px var(--ink)', display: 'flex', alignItems: 'center', justifyContent: 'center', flex: 'none' }}>
                          {revd && <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="#17162B" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d="M5 12l5 5 9-10" /></svg>}
                        </span>
                        <span>
                          <span style={{ display: 'block', fontSize: 13.5 }}>{revd ? `Granskat av dig ${revWhen(revd)}` : `Markera moment ${s.k} som granskat`}</span>
                          <span style={{ display: 'block', fontSize: 12, color: 'var(--ink-2)' }}>{revd ? 'Klicka för att ångra' : 'Du har gått igenom posterna och källorna'}</span>
                        </span>
                      </button>
                    </div>
                  )}
                </>
              )}
            </div>
          )
        })}

        {visible.length === 0 && optVisible.length === 0 && <div style={{ padding: '32px 16px', fontSize: 14, color: 'var(--ink-2)' }}>Inga poster matchar filtret.</div>}

        {!filtering && (
          <div style={gridRow({ padding: '16px', alignItems: 'center' })} data-testid="mo-total">
            <span />
            <span style={{ gridColumn: 'span 2', minWidth: 0 }}>
              <span style={{ display: 'block', fontSize: 15, fontWeight: 500 }}>Totalt</span>
              {leftOut && <span className="num" style={{ display: 'block', fontSize: 12.5, color: 'var(--ink-2)', marginTop: 2 }}>{leftOut}</span>}
            </span>
            <span className="num" style={{ textAlign: 'right', fontSize: 15, fontWeight: 500 }}>{fmtH(calc.total)} h</span>
            <span />
          </div>
        )}
      </div>

      {optVisible.length > 0 && (
        <div className="card" style={{ overflow: 'hidden', marginTop: 16 }} data-testid="mo-options">
          <div style={{ ...gridRow({ padding: '14px 16px', alignItems: 'center', borderBottom: '1px solid var(--head)' }), background: 'var(--sechead)' }}>
            <span style={{ display: 'flex', justifyContent: 'center' }}><StatusGlyph kind="ring" /></span>
            <span style={{ gridColumn: 'span 2', minWidth: 0 }}>
              <span style={{ display: 'block', fontSize: 14, fontWeight: 500 }}>Optioner, utanför totalen</span>
            </span>
            <span className="num" style={{ textAlign: 'right', fontSize: 14, fontWeight: 500 }}>{fmtH1(optH)} h</span>
            <span />
          </div>
          {optVisible.map((p) => <PostRow key={p.nr} p={p} selected={selNr === p.nr} />)}
        </div>
      )}
      </>}
    </main>
  )
}

