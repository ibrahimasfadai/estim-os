/** Page viewer: webp page with % boxes and hanging tags, the shown quote as text, zoom, thumbnails, opening zoomed
 * on the focused boxes, and pulse. */
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { Minus, Plus } from 'lucide-react'
import type { Doc, ProjectBundle, ProjectId, Rect } from '../types/bundle'
import { api, asset, privateSession } from '../projects'
import { SafeImg } from './SafeImg'
import { Thumbs } from './Thumbs'

/** mark: a ring around a label that code counted for the selected line. */
export interface ViewBox { rect: Rect; tag?: string; focus: boolean; label: string; onClick?: () => void; mark?: boolean }

interface PageProps {
  doc: Pick<Doc, 'id' | 'name'>
  p: number
  ar: number
  boxes: ViewBox[]
  focusKey: string
  pulse?: boolean
  header: ReactNode
  quote?: string
  /** Said under the quote: the page's text is machine-read (truth.ts machineRead). */
  note?: string | null
  defaultZoom: number
  baseMax?: number
}

interface Props extends PageProps {
  id: ProjectId
  b: ProjectBundle
  doc: Doc
  pages: number
  onPage: (p: number) => void
  thumbs?: boolean
  arOf?: (p: number) => number
}

const ZMIN = 0.6, ZMAX = 4
const ZFIT = 3 // the most a highlight is zoomed in to fill the viewer
const AIR = 12 // px between the highlight and the edge of the viewer

export function PageView({ id, b, doc, p, pages, onPage, thumbs = true, arOf, ...props }: Props) {
  const strip = thumbs && pages > 1 && <Thumbs id={id} b={b} doc={doc} pages={pages} p={p} onPage={onPage} arOf={arOf} />
  const src = usePage(asset.page(id, doc.id, p))
  return <PageImage {...props} doc={doc} p={p} src={src} summary={doc.pages[p - 1]?.summary} strip={strip} />
}

/** A page's address. In a private session an <img> cannot send the tab's header, so the page is fetched into the tab;
 * until it is in, and when it is missing, the page shows no picture. */
function usePage(url: string): string {
  const [object, setObject] = useState('')
  useEffect(() => {
    if (!privateSession()) return
    const controller = new AbortController()
    let made = ''
    void api(url, { signal: controller.signal }).then(async (r) => {
      if (!r.ok) return
      const data = await r.blob()
      if (!controller.signal.aborted) setObject(made = URL.createObjectURL(data))
    }).catch(() => {})
    return () => { controller.abort(); if (made) URL.revokeObjectURL(made); setObject('') }
  }, [url])
  return privateSession() ? object : url
}

/** A cited page can be shown before a bundle exists. Only the finished project can browse the other pages. */
export function PageImage({ src, summary, strip, onError, doc, p, ar, boxes, focusKey, pulse, header, quote, note, defaultZoom, baseMax = 760 }:
  PageProps & { src: string; summary?: string; strip?: ReactNode; onError?: () => void }) {
  const scroll = useRef<HTMLDivElement>(null)
  const [zoom, setZoom] = useState(defaultZoom)
  const [cw, setCw] = useState(0)
  const [pulseKey, setPulseKey] = useState(0)
  const lastPage = useRef(`${doc.id}|${p}`)
  const jump = useRef(true) // the next scroll is instant: the page changed
  const fitted = useRef('')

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
  // ~60 ms after render: zoom once per highlight so the focused boxes fill the viewer, then centre them
  // (with nothing focused, the first box is shown at the zoom it has)
  useEffect(() => {
    const pageId = `${doc.id}|${p}`
    if (pageId !== lastPage.current) jump.current = true
    lastPage.current = pageId
    const t = setTimeout(() => {
      const c = scroll.current
      if (!c) return
      const focused = [...c.querySelectorAll<HTMLElement>('[data-focus="true"]')]
      const els = focused.length ? focused : [...c.querySelectorAll<HTMLElement>('[data-box]')].slice(0, 1)
      if (!els.length) { if (jump.current) c.scrollTo({ top: 0, left: 0 }); jump.current = false; return }
      const rs = els.map((e) => e.getBoundingClientRect())
      const u = { top: Math.min(...rs.map((r) => r.top)), left: Math.min(...rs.map((r) => r.left)), bottom: Math.max(...rs.map((r) => r.bottom)), right: Math.max(...rs.map((r) => r.right)) }
      const w = u.right - u.left, h = u.bottom - u.top
      const fit = `${focusKey}|${defaultZoom}`
      if (focused.length && fitted.current !== fit && w > 0 && h > 0) {
        fitted.current = fit
        const z = clampZ(Math.min(ZFIT, zoom * (c.clientWidth - 54 - 2 * AIR) / w, zoom * (c.clientHeight - 28 - 2 * AIR) / h))
        if (z !== zoom) { setZoom(z); return } // this runs again at the new zoom and centres
      }
      const cr = c.getBoundingClientRect()
      const top = u.top - cr.top + c.scrollTop - Math.max(AIR, (c.clientHeight - h) / 2)
      const left = u.left - cr.left + c.scrollLeft - Math.max(AIR + 40, (c.clientWidth - w) / 2) // 40: room for the tag
      c.scrollTo({ top: Math.max(0, top), left: Math.max(0, left), behavior: jump.current ? 'auto' : 'smooth' })
      jump.current = false
      setPulseKey((k) => k + 1)
    }, 60)
    return () => clearTimeout(t)
  }, [doc.id, p, focusKey, zoom, measured, boxed, defaultZoom])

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
  const zl = `${Math.round(zoom * 100)} %`

  return (
    <div className="pv" data-testid="source-viewer" style={{ display: 'flex', flexDirection: 'column', minHeight: 0, flex: '1 1 auto' }}>
      <div style={bar}>
        {header}
        <span style={{ display: 'flex', gap: 4, alignItems: 'center', flex: 'none' }}>
          <button className="ib" style={ib} onClick={() => setZoom((z) => clampZ(z / 1.25))} disabled={zoom <= ZMIN + 0.001} aria-label="Zooma ut"><Minus size={14} strokeWidth={1.6} /></button>
          <span className="num" style={{ fontSize: 12, minWidth: 42, textAlign: 'center' }}>{zl}</span>
          <button className="ib" style={ib} onClick={() => setZoom((z) => clampZ(z * 1.25))} disabled={zoom >= ZMAX - 0.001} aria-label="Zooma in"><Plus size={14} strokeWidth={1.6} /></button>
        </span>
      </div>
      {quote && <div data-testid="source-quote" title={quote} style={quoteS}>”{quote}”</div>}
      {quote && note && <div data-testid="source-note" style={noteS}>{note}</div>}
      {strip && <div className="pv-thumbs">{strip}</div>}
      <div ref={scroll} data-testid="source-page" className={pulse ? 'kp-pulse' : undefined} style={scrollStyle}>
        <div style={{ position: 'relative', margin: '0 auto', background: '#fff', borderRadius: 4, boxShadow: 'var(--sh-page)', width, aspectRatio: `${1 / (ar || 1.414)}` }} aria-label={`${doc.name}, sida ${p}`}>
          {src && <SafeImg key={src} src={src} onError={onError} eager style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', display: 'block', borderRadius: 4 }} />}
          {boxes.map((bx, i) => <Box key={i} bx={bx} pulseKey={pulseKey} hoverPulse={!!pulse} />)}
        </div>
      </div>
      {summary && !quote && (
        <div style={{ flex: 'none', padding: '9px 12px', borderTop: '1px solid var(--row)', fontSize: 12.5, color: 'var(--ink-2)' }} className="ell" title={summary}>{summary}</div>
      )}
    </div>
  )
}

function Box({ bx, pulseKey, hoverPulse }: { bx: ViewBox; pulseKey: number; hoverPulse: boolean }) {
  const [x, y, w, h] = bx.rect
  const style: React.CSSProperties = {
    position: 'absolute', left: `${x}%`, top: `${y}%`, width: `${w}%`, height: `${h}%`, borderRadius: bx.mark ? '50%' : 3, padding: 0, border: 0,
    background: bx.focus ? 'var(--box-f)' : 'var(--box)',
    outline: bx.focus ? '2px solid var(--box-fbd)' : '1px solid var(--box-bd)',
    zIndex: bx.focus ? 2 : 1,
    animation: bx.focus ? (hoverPulse ? 'kpPulse 1.1s ease-in-out infinite' : 'kpPulse 1.1s ease-in-out 3') : undefined,
    cursor: bx.onClick ? 'pointer' : 'default',
  }
  const tag = bx.tag ? <span style={{ ...tagS, background: bx.focus ? 'var(--ink)' : '#fff', color: bx.focus ? '#fff' : 'var(--ink)' }}>{bx.tag}</span> : null
  if (bx.onClick) return <button key={bx.focus ? pulseKey : 0} className="b" data-box="1" data-focus={bx.focus} aria-label={bx.label} title={bx.label} onClick={bx.onClick} style={style}>{tag}</button>
  return <span key={bx.focus ? pulseKey : 0} data-box="1" data-focus={bx.focus} data-mark={bx.mark || undefined} title={bx.label} style={style}>{tag}</span>
}

const clampZ = (z: number) => Math.min(ZMAX, Math.max(ZMIN, Math.round(z * 100) / 100))
const bar: React.CSSProperties = { display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, padding: '8px 10px 8px 12px', borderBottom: '1px solid var(--row)', flex: 'none', minHeight: 50 }
const ib: React.CSSProperties = { width: 30, height: 30 }
const quoteS: React.CSSProperties = { flex: 'none', padding: '8px 12px', borderBottom: '1px solid var(--row)', fontSize: 13, lineHeight: 1.45, display: '-webkit-box', WebkitLineClamp: 3, WebkitBoxOrient: 'vertical', overflow: 'hidden' }
const noteS: React.CSSProperties = { flex: 'none', padding: '6px 12px', borderBottom: '1px solid var(--row)', fontSize: 12, lineHeight: 1.4, color: 'var(--ink-2)' }
const tagS: React.CSSProperties = { position: 'absolute', right: '100%', top: '50%', transform: 'translateY(-50%)', marginRight: 5, font: '500 11px/1 var(--font)', fontVariantNumeric: 'tabular-nums', padding: '3px 5px', borderRadius: 4, whiteSpace: 'nowrap', boxShadow: '0 1px 2px rgba(16,24,40,.15)', pointerEvents: 'none' }
export const scrollStyle: React.CSSProperties = {
  position: 'relative', overflow: 'auto', flex: '1 1 auto', minHeight: 0,
  backgroundColor: 'rgba(0,0,0,.035)', backgroundImage: 'radial-gradient(#DCDCE2 1px, transparent 1px)', backgroundSize: '14px 14px',
  padding: '14px 14px 14px 40px', overscrollBehavior: 'contain',
}
