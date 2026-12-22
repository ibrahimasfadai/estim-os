// Owner: U3. The sticky source panel: context card, splitter, source viewer. Bredda / Smalare / Dölj.
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { ChevronsLeftRight, ChevronsRightLeft, Maximize2, X } from 'lucide-react'
import { useParams } from 'react-router'
import { refsOf, useProject } from '../context'
import { useStore } from '../../state/store'
import { Splitter, SPLIT_DEFAULT } from '../../viewers/Splitter'
import { ContextCard, sectionRefs } from './ContextCard'
import { SourceViewer, type ViewMode } from './SourceViewer'
import { onRequest, takePending } from './bus'
import { useShellUi } from '../../app/ui'
import { useFileAt, useOpenInUnderlag } from '../underlag'

export default function Kallpanel() {
  const { b, sel, target, select } = useProject()
  const panel = useStore((s) => s.ui.panel)
  const peek = useShellUi((s) => s.panelPeek)
  const setPeek = useShellUi((s) => s.setPanelPeek)
  // Underlag shows its pages itself
  const onUnderlag = useParams().tab === 'underlag'
  const { go } = useFileAt()
  const toUnderlag = useOpenInUnderlag()
  // the panel takes room once something with a source is picked, or when opened from the header
  const hidden = onUnderlag || panel === 'closed' || (!sel && !target && !peek)
  const split = useStore((s) => s.ui.split)
  const setUi = useStore((s) => s.setUi)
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

  // refs opened from outside the provider (search); on Underlag their page opens there
  useEffect(() => {
    const take = () => {
      const p = takePending()
      if (p && onUnderlag) go(p.ref, p.sel, p.ref)
      else if (p) select(p.sel, p.ref)
    }
    take()
    return onRequest(take)
  }, [select, onUnderlag, go])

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

  if (hidden) return null
  // the viewer takes its share (ui.split), and the room a short context card leaves free
  // drawings get at least two thirds of the column
  const isDrawing = !!shown && b.docs.find((d) => d.id === shown.d)?.view === 'deepzoom'
  const sp = Math.max(split || SPLIT_DEFAULT, isDrawing ? 0.66 : 0)
  // until the estimator drags it, the page keeps 300 px under the viewer's head on a small laptop screen
  const viewerH = dims.body ? Math.round(Math.min(dims.body - 18 - 96, Math.max(sp * dims.body, split ? 0 : 420, dims.body - 18 - dims.content - 16))) : 0
  const wide = panel === 'wide'
  const mode: ViewMode = wide ? 'wide' : 'narrow'

  return (
    <aside ref={aside} data-testid="kallpanel" aria-label="Källa i underlaget"
      style={{ flex: wide ? '1 1 62%' : '1 1 480px', maxWidth: wide ? 1040 : 640, minWidth: 0, alignSelf: 'stretch', background: 'rgba(255,255,255,.92)', backdropFilter: 'blur(22px)', WebkitBackdropFilter: 'blur(22px)', borderLeft: '1px solid var(--border)', borderTopLeftRadius: 18, transition: 'flex-basis .2s ease, max-width .2s ease', animation: 'panelIn .22s ease both' }}>
      <div ref={col} style={{ position: 'sticky', top: 0, height: colH ? `${colH}px` : '100vh', display: 'flex', flexDirection: 'column', padding: '18px 18px 0' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 14, flex: 'none' }}>
          <span className="lbl">Källa i underlaget</span>
          <span style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
            {shown && <button className="btnp" onClick={() => toUnderlag(shown, sel)} style={hb}><Maximize2 size={12} strokeWidth={1.8} />Öppna i Underlag</button>}
            <button className="btn" data-testid="panel-wide" onClick={() => setUi({ panel: wide ? 'open' : 'wide' })} aria-pressed={wide}
              aria-label={wide ? 'Gör källpanelen smalare' : 'Gör källpanelen bredare så att sidan går att läsa'} style={hb}>
              {wide ? <ChevronsRightLeft size={13} strokeWidth={1.6} /> : <ChevronsLeftRight size={13} strokeWidth={1.6} />}{wide ? 'Smalare' : 'Bredda'}
            </button>
            <button className="ib" onClick={() => { setUi({ panel: 'closed' }); setPeek(false) }} aria-label="Dölj källpanelen" style={{ width: 30, height: 30, background: 'transparent' }}><X size={14} strokeWidth={1.6} /></button>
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
                <SourceViewer shown={shown} refs={refs} mode={mode} pulse={pulse} />
              </div>
            </div>
          </>
        )}
        </div>
      </div>
    </aside>
  )
}

const hb: React.CSSProperties = { height: 30, padding: '0 12px', fontSize: 12.5, gap: 6 }
