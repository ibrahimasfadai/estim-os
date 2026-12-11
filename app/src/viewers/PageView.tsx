/** Page viewer: webp page with % boxes and hanging tags, zoom, thumbnails, focus auto-scroll and pulse. */
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { Minus, Plus } from 'lucide-react'
import type { Doc, ProjectBundle, ProjectId, Rect } from '../types/bundle'
import { asset } from '../projects'
import { SafeImg } from './SafeImg'
import { Thumbs } from './Thumbs'

export interface ViewBox { rect: Rect; tag?: string; focus: boolean; label: string; onClick?: () => void }

interface Props {
  id: ProjectId
  b: ProjectBundle
  doc: Doc
  p: number
  pages: number
  ar: number
  boxes: ViewBox[]
  focusKey: string
  pulse?: boolean
  header: ReactNode
  defaultZoom: number
  baseMax?: number
  onPage: (p: number) => void
  thumbs?: boolean
  arOf?: (p: number) => number
}

const ZMIN = 0.6, ZMAX = 4

export function PageView({ id, b, doc, p, pages, ar, boxes, focusKey, pulse, header, defaultZoom, baseMax = 760, onPage, thumbs = true, arOf }: Props) {
  const scroll = useRef<HTMLDivElement>(null)
  const [zoom, setZoom] = useState(defaultZoom)
  const [cw, setCw] = useState(0)
  const [pulseKey, setPulseKey] = useState(0)
  const lastPage = useRef(`${doc.id}|${p}`)

  useEffect(() => setZoom(defaultZoom), [doc.id, defaultZoom])

  useLayoutEffect(() => {
    const el = scroll.current
    if (!el) return
    const ro = new ResizeObserver(() => setCw(el.clientWidth - 54))
    ro.observe(el)
    setCw(el.clientWidth - 54)
    return () => ro.disconnect()
  }, [])

  const measured = cw > 0
  const boxed = boxes.length > 0 // the boxes come after the page's lines have loaded
  // auto-scroll to the focused box (or the first box) ~60 ms after render
  useEffect(() => {
    const pageId = `${doc.id}|${p}`
    const samePage = pageId === lastPage.current
    lastPage.current = pageId
    const t = setTimeout(() => {
      const c = scroll.current
      if (!c) return
      const f = (c.querySelector('[data-focus="true"]') ?? c.querySelector('[data-box]')) as HTMLElement | null
      if (!f) { if (!samePage) c.scrollTo({ top: 0, left: 0 }); return }
      const cr = c.getBoundingClientRect(), fr = f.getBoundingClientRect()
      const top = Math.max(0, fr.top - cr.top + c.scrollTop - 90)
      const right = fr.right - cr.left + c.scrollLeft
      const boxL = fr.left - cr.left + c.scrollLeft
      const left = right <= c.clientWidth - 24 ? 0 : Math.max(0, Math.min(boxL - 60, right - c.clientWidth + 24))
      c.scrollTo({ top, left, behavior: samePage ? 'smooth' : 'auto' })
      setPulseKey((k) => k + 1)
    }, 60)
    return () => clearTimeout(t)
  }, [doc.id, p, focusKey, zoom, measured, boxed])

  // pinch / ctrl+wheel zoom
  useEffect(() => {
    const el = scroll.current
    if (!el) return
    const onWheel = (e: WheelEvent) => {
      if (!e.ctrlKey) return
      e.preventDefault()
      setZoom((z) => clampZ(z * Math.exp(-e.deltaY * 0.01)))
    }
    el.addEventListener('wheel', onWheel, { passive: false })
    return () => el.removeEventListener('wheel', onWheel)
  }, [])

  const base = Math.min(Math.max(cw, 200), baseMax)
  const width = Math.round(base * zoom)
  const summary = doc.pages[p - 1]?.summary
  const zl = `${Math.round(zoom * 100)} %`

  return (
    <div style={{ display: 'flex', flexDirection: 'column', minHeight: 0, flex: '1 1 auto' }}>
      <div style={bar}>
        {header}
        <span style={{ display: 'flex', gap: 4, alignItems: 'center', flex: 'none' }}>
          <button className="ib" style={ib} onClick={() => setZoom((z) => clampZ(z / 1.25))} disabled={zoom <= ZMIN + 0.001} aria-label="Zooma ut"><Minus size={14} strokeWidth={1.6} /></button>
          <span className="num" style={{ fontSize: 12, minWidth: 42, textAlign: 'center' }}>{zl}</span>
          <button className="ib" style={ib} onClick={() => setZoom((z) => clampZ(z * 1.25))} disabled={zoom >= ZMAX - 0.001} aria-label="Zooma in"><Plus size={14} strokeWidth={1.6} /></button>
        </span>
      </div>
      {thumbs && pages > 1 && <Thumbs id={id} b={b} doc={doc} pages={pages} p={p} onPage={onPage} arOf={arOf} />}
      <div ref={scroll} className={pulse ? 'kp-pulse' : undefined} style={scrollStyle}>
        <div style={{ position: 'relative', margin: '0 auto', background: '#fff', borderRadius: 4, boxShadow: 'var(--sh-page)', width, aspectRatio: `${1 / (ar || 1.414)}` }} aria-label={`${doc.name}, sida ${p}`}>
          <SafeImg key={`${doc.id}-${p}`} src={asset.page(id, doc.id, p)} eager style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', display: 'block', borderRadius: 4 }} />
          {boxes.map((bx, i) => <Box key={i} bx={bx} pulseKey={pulseKey} hoverPulse={!!pulse} />)}
        </div>
      </div>
      {summary && (
        <div style={{ flex: 'none', padding: '9px 12px', borderTop: '1px solid var(--row)', fontSize: 12.5, color: 'var(--ink-2)' }} className="ell" title={summary}>{summary}</div>
      )}
    </div>
  )
}

function Box({ bx, pulseKey, hoverPulse }: { bx: ViewBox; pulseKey: number; hoverPulse: boolean }) {
  const [x, y, w, h] = bx.rect
  const style: React.CSSProperties = {
    position: 'absolute', left: `${x}%`, top: `${y}%`, width: `${w}%`, height: `${h}%`, borderRadius: 3, padding: 0, border: 0,
    background: bx.focus ? 'var(--box-f)' : 'var(--box)',
    outline: bx.focus ? '2px solid var(--box-fbd)' : '1px solid var(--box-bd)',
    zIndex: bx.focus ? 2 : 1,
    animation: bx.focus ? (hoverPulse ? 'kpPulse 1.1s ease-in-out infinite' : 'kpPulse 1.1s ease-in-out 3') : undefined,
    cursor: bx.onClick ? 'pointer' : 'default',
  }
  const tag = bx.tag ? <span style={{ ...tagS, background: bx.focus ? 'var(--ink)' : '#fff', color: bx.focus ? '#fff' : 'var(--ink)' }}>{bx.tag}</span> : null
  if (bx.onClick) return <button key={bx.focus ? pulseKey : 0} className="b" data-box="1" data-focus={bx.focus} aria-label={bx.label} title={bx.label} onClick={bx.onClick} style={style}>{tag}</button>
  return <span key={bx.focus ? pulseKey : 0} data-box="1" data-focus={bx.focus} title={bx.label} style={style}>{tag}</span>
}

const clampZ = (z: number) => Math.min(ZMAX, Math.max(ZMIN, Math.round(z * 100) / 100))
const bar: React.CSSProperties = { display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, padding: '8px 10px 8px 12px', borderBottom: '1px solid var(--row)', flex: 'none', minHeight: 50 }
const ib: React.CSSProperties = { width: 30, height: 30 }
const tagS: React.CSSProperties = { position: 'absolute', right: '100%', top: '50%', transform: 'translateY(-50%)', marginRight: 5, font: '500 11px/1 var(--font)', fontVariantNumeric: 'tabular-nums', padding: '3px 5px', borderRadius: 4, whiteSpace: 'nowrap', boxShadow: '0 1px 2px rgba(16,24,40,.15)', pointerEvents: 'none' }
export const scrollStyle: React.CSSProperties = {
  position: 'relative', overflow: 'auto', flex: '1 1 auto', minHeight: 0,
  backgroundColor: 'rgba(0,0,0,.035)', backgroundImage: 'radial-gradient(#DCDCE2 1px, transparent 1px)', backgroundSize: '14px 14px',
  padding: '14px 14px 14px 40px', overscrollBehavior: 'contain',
}
