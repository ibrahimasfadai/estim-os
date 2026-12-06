// Owner: U3. The sticky source panel: context card, splitter, source viewer. Bredda / Helskärm / Dölj.
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { useParams } from 'react-router'
import { ChevronsLeftRight, ChevronsRightLeft, Maximize2, X } from 'lucide-react'
import { refsOf, useProject } from '../context'
import { useStore } from '../../state/store'
import { Splitter, SPLIT_DEFAULT } from '../../viewers/Splitter'
import { ContextCard, sectionRefs } from './ContextCard'
import { SourceViewer, type ViewMode } from './SourceViewer'
import { onRequest, takePending } from './bus'
import { WIDE_TABS } from '../../app/nav'

export default function Kallpanel() {
  const { b, sel, target, select } = useProject()
  const { tab } = useParams()
  const panel = useStore((s) => s.ui.panel)
  // summary tabs use the full width until something with a source is picked
  const hidden = panel === 'closed' || (!sel && !target && !!tab && WIDE_TABS.has(tab))
  const split = useStore((s) => s.ui.split)
  const setUi = useStore((s) => s.setUi)
  const [full, setFull] = useState(false)
  const [pulse, setPulse] = useState(false)
  const col = useRef<HTMLDivElement>(null)
  const aside = useRef<HTMLElement>(null)
  const [colH, setColH] = useState<number | null>(null)
  const body = useRef<HTMLDivElement>(null)
  const topInner = useRef<HTMLDivElement>(null)
  const [dims, setDims] = useState({ body: 0, content: 0 })
  useLayoutEffect(() => {
    const a = body.current, c = topInner.current
    if (!a || !c) return
    const ro = new ResizeObserver(() => setDims({ body: a.clientHeight, content: c.offsetHeight }))
    ro.observe(a); ro.observe(c)
    return () => ro.disconnect()
  }, [hidden, panel])

  // refs opened from outside the provider (search)
  useEffect(() => {
    const take = () => { const p = takePending(); if (p) { select(p.sel, p.ref); if (useStore.getState().ui.panel === 'closed') setUi({ panel: 'open' }) } }
    take()
    return onRequest(take)
  }, [select, setUi])

  const secRefs = useMemo(() => (sel?.startsWith('s:') ? sectionRefs(b, sel.slice(2)) : []), [b, sel])
  const refs = useMemo(() => (sel?.startsWith('s:') ? secRefs.map((x) => x.ref) : refsOf(b, sel)), [b, sel, secRefs])
  const shown = target ?? (sel?.startsWith('s:') ? secRefs[0]?.ref ?? null : null)

  // the column fills the visible viewport below the header, also before the page scrolls
  useLayoutEffect(() => {
    if (hidden) return
    let raf = 0
    const fit = () => {
      cancelAnimationFrame(raf)
      raf = requestAnimationFrame(() => {
        const a = aside.current
        if (!a) return
        const top = Math.max(0, a.getBoundingClientRect().top)
        setColH(Math.round(window.innerHeight - top))
      })
    }
    fit()
    window.addEventListener('scroll', fit, { passive: true, capture: true })
    window.addEventListener('resize', fit)
    return () => { cancelAnimationFrame(raf); window.removeEventListener('scroll', fit, { capture: true }); window.removeEventListener('resize', fit) }
  }, [hidden, panel])

  useEffect(() => {
    if (!full) return
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') { e.preventDefault(); setFull(false) } }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [full])
  useEffect(() => { if (!shown) setFull(false) }, [shown])

  if (hidden) return null
  // the viewer takes its share (ui.split), and the room a short context card leaves free
  // drawings get at least two thirds of the column
  const isDrawing = !!shown && b.docs.find((d) => d.id === shown.d)?.view === 'deepzoom'
  const sp = Math.max(split || SPLIT_DEFAULT, isDrawing ? 0.66 : 0)
  const viewerH = dims.body ? Math.round(Math.min(dims.body - 18 - 96, Math.max(sp * dims.body, dims.body - 18 - dims.content - 16))) : 0
  const wide = panel === 'wide'
  const mode: ViewMode = wide ? 'wide' : 'narrow'

  return (
    <aside ref={aside} data-testid="kallpanel" aria-label="Källa i underlaget"
      style={{ flex: wide ? '1 1 62%' : '1 1 480px', maxWidth: wide ? 1040 : 640, minWidth: 0, alignSelf: 'stretch', background: 'rgba(255,255,255,.92)', backdropFilter: 'blur(22px)', WebkitBackdropFilter: 'blur(22px)', borderLeft: '1px solid var(--border)', borderTopLeftRadius: 18, transition: 'flex-basis .2s ease, max-width .2s ease' }}>
      <div ref={col} style={{ position: 'sticky', top: 0, height: colH ? `${colH}px` : '100vh', display: 'flex', flexDirection: 'column', padding: '18px 18px 0' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 14, flex: 'none' }}>
          <span className="lbl">Källa i underlaget</span>
          <span style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
            <button className="btn" data-testid="panel-wide" onClick={() => setUi({ panel: wide ? 'open' : 'wide' })} aria-pressed={wide} style={hb}>
              {wide ? <ChevronsRightLeft size={14} strokeWidth={1.6} /> : <ChevronsLeftRight size={14} strokeWidth={1.6} />}{wide ? 'Smalare' : 'Bredda'}
            </button>
            {shown && (
              <button className="btn" data-testid="panel-fullscreen" onClick={() => setFull(true)} style={hb}><Maximize2 size={13} strokeWidth={1.6} />Helskärm</button>
            )}
            <button className="ib" onClick={() => setUi({ panel: 'closed' })} aria-label="Dölj källpanelen" title="Dölj källpanelen" style={{ width: 32, height: 32, background: 'transparent' }}><X size={15} strokeWidth={1.6} /></button>
          </span>
        </div>
        <div ref={body} style={{ flex: '1 1 auto', minHeight: 0, display: 'flex', flexDirection: 'column' }}>
        <div style={{ flex: '1 1 auto', minHeight: 96, overflowY: 'auto', margin: '0 -18px', padding: '0 18px 14px', overscrollBehavior: 'contain' }}>
          <div ref={topInner}><ContextCard sel={sel} shown={shown} onPulse={setPulse} sectionRefs={secRefs} /></div>
        </div>
        {shown && (
          <>
            <Splitter value={split || SPLIT_DEFAULT} onChange={(v) => setUi({ split: v })} col={body} />
            <div style={{ flex: 'none', height: viewerH ? `${viewerH}px` : `${Math.round((split || SPLIT_DEFAULT) * 100)}%`, display: 'flex', flexDirection: 'column', paddingBottom: 14, minHeight: 0 }}>
              <div className="card" style={{ overflow: 'hidden', flex: '1 1 auto', minHeight: 0, display: 'flex', flexDirection: 'column', borderRadius: 16 }}>
                {full
                  ? <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 13, color: 'var(--ink-2)' }}>Visas i helskärm</div>
                  : <SourceViewer shown={shown} refs={refs} mode={mode} pulse={pulse} />}
              </div>
            </div>
          </>
        )}
        </div>
      </div>
      {full && shown && createPortal(<Fullscreen onClose={() => setFull(false)}><SourceViewer shown={shown} refs={refs} mode="full" pulse={pulse} /></Fullscreen>, document.body)}
    </aside>
  )
}

function Fullscreen({ onClose, children }: { onClose: () => void; children: React.ReactNode }) {
  const { b, sel } = useProject()
  const title = selTitle(b, sel)
  return (
    <div role="dialog" aria-label="Källa i helskärm" style={{ position: 'fixed', inset: 0, zIndex: 80, background: '#fff', display: 'flex', flexDirection: 'column', animation: 'fadeIn .16s ease both' }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, padding: '12px 18px', borderBottom: '1px solid var(--border)', flex: 'none' }}>
        <span style={{ minWidth: 0, display: 'flex', alignItems: 'baseline', gap: 10 }}>
          <span className="lbl" style={{ flex: 'none' }}>Källa i underlaget</span>
          {title && <span className="ell" style={{ fontSize: 14.5, fontWeight: 500 }}>{title}</span>}
        </span>
        <span style={{ display: 'flex', alignItems: 'center', gap: 8, flex: 'none' }}>
          <span className="mono" style={{ fontSize: 11, border: '1px solid var(--head)', borderRadius: 6, padding: '2px 7px', color: 'var(--ink-2)' }}>Esc</span>
          <button className="btn" onClick={onClose} style={{ height: 34, fontSize: 13, padding: '0 14px' }}><X size={14} strokeWidth={1.6} />Stäng helskärm</button>
        </span>
      </div>
      <div style={{ flex: '1 1 auto', minHeight: 0, display: 'flex', flexDirection: 'column' }}>{children}</div>
    </div>
  )
}

function selTitle(b: import('../../types/bundle').ProjectBundle, sel: string | null): string {
  if (!sel) return ''
  const [k, a, c] = sel.split(':')
  switch (k) {
    case 'p': { const p = b.posts.find((x) => x.nr === a); return p ? `Post ${p.nr} · ${p.name}` : '' }
    case 's': { const s = b.sections.find((x) => x.k === a); return s ? `Moment ${s.k} · ${s.name}` : '' }
    case 'q': { const q = b.questions.find((x) => x.id === a); return q ? `Fråga ${q.n} · ${q.text}` : '' }
    case 'r': return b.risks.find((x) => x.id === a)?.title ?? ''
    case 't': return b.terms.find((x) => x.id === a)?.title ?? ''
    case 'f': return b.flags.find((x) => x.id === a)?.title ?? ''
    case 'k': return b.krav.find((x) => x.id === a)?.text ?? ''
    case 'c': return b.checklist.find((x) => x.id === a)?.label ?? ''
    case 'prod': return b.products.find((x) => x.id === a)?.name ?? ''
    case 'sym': return c ?? ''
    default: return ''
  }
}

const hb: React.CSSProperties = { height: 32, padding: '0 12px', fontSize: 12.5, gap: 6 }
