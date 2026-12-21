/** Page viewer: webp page with % boxes and hanging tags, zoom, thumbnails, and opening scrolled to the focused box. */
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
  /** Buttons before the zoom: the page or reference arrows. */
  nav?: ReactNode
  /** A line above the page: a scanned page says so. */
  note?: ReactNode
  /** Share of the viewer's width: 1 is the page as wide as the viewer. */
  defaultZoom: number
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
// where the focused box lands: this far below the top and from the left of the viewer
const TOP = 90, LEFT = 60

export function PageView({ id, b, doc, p, pages, onPage, thumbs = true, arOf, ...props }: Props) {
  const strip = thumbs && pages > 1 && <Thumbs id={id} b={b} doc={doc} pages={pages} p={p} onPage={onPage} arOf={arOf} />
  const src = usePage(asset.page(id, doc.id, p))
  return <PageImage {...props} doc={doc} p={p} src={src} summary={doc.pages[p - 1]?.summary} strip={strip} />
}

/** A page's address. In a private session an <img> cannot send the tab's header, so the page is fetched into the tab;
 * until it is in, and when it is missing or refused, the page is the white sheet with its boxes (D62). */
function usePage(url: string): string {
  const [object, setObject] = useState('')
  useEffect(() => {
    if (!privateSession()) return
    const controller = new AbortController()
    let made = ''
    void api(url, { signal: controller.signal }, null).then(async (r) => {
      if (!r.ok) return
      const data = await r.blob()
      if (!controller.signal.aborted) setObject(made = URL.createObjectURL(data))
    }).catch(() => {})
    return () => { controller.abort(); if (made) URL.revokeObjectURL(made); setObject('') }
  }, [url])
  return privateSession() ? object : url
}

/** A cited page can be shown before a bundle exists. Only the finished project can browse the other pages. */
export function PageImage({ src, summary, strip, onError, doc, p, ar, boxes, focusKey, pulse, header, nav, note, defaultZoom }:
  PageProps & { src: string; summary?: string; strip?: ReactNode; onError?: () => void }) {
  const scroll = useRef<HTMLDivElement>(null)
  const [zoom, setZoom] = useState(defaultZoom)
  const [cw, setCw] = useState(0)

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
  const boxed = boxes.length > 0
  // the zoom stays; the page scrolls so the focused box, or else the first box, sits near the top left with the sheet
  // around it
  useEffect(() => {
    const t = setTimeout(() => {
      const c = scroll.current
      if (!c) return
      const f = c.querySelector<HTMLElement>('[data-focus="true"]') ?? c.querySelector<HTMLElement>('[data-box]')
      if (!f) { c.scrollTo({ top: 0, left: 0 }); return }
      const page = f.offsetParent as HTMLElement | null
      const y = f.offsetTop + (page && page !== c ? page.offsetTop : 0)
      const x = f.offsetLeft + (page && page !== c ? page.offsetLeft : 0)
      c.scrollTo({ top: Math.max(0, y - TOP), left: Math.max(0, x - LEFT) })
    }, 60)
    return () => clearTimeout(t)
  }, [doc.id, p, focusKey, zoom, measured, boxed])

  const width = Math.round(Math.max(cw, 200) * zoom)
  const zl = `${Math.round(zoom * 100)} %`

  return (
    <div className="pv" data-testid="source-viewer" style={{ display: 'flex', flexDirection: 'column', minHeight: 0, flex: '1 1 auto' }}>
      <div style={bar}>
        {header}
        <span style={{ display: 'flex', gap: 4, alignItems: 'center', flex: 'none' }}>
          {nav}
          <button className="ib" style={{ ...ib, marginLeft: nav ? 4 : 0 }} onClick={() => setZoom((z) => clampZ(z / 1.25))} disabled={zoom <= ZMIN + 0.001} aria-label="Zooma ut"><Minus size={14} strokeWidth={1.6} /></button>
          <span className="num" style={{ fontSize: 11.5, minWidth: 38, textAlign: 'center' }}>{zl}</span>
          <button className="ib" style={ib} onClick={() => setZoom((z) => clampZ(z * 1.25))} disabled={zoom >= ZMAX - 0.001} aria-label="Zooma in"><Plus size={14} strokeWidth={1.6} /></button>
        </span>
      </div>
      {note && <div data-testid="source-note" style={noteS}>{note}</div>}
      {strip && <div className="pv-thumbs">{strip}</div>}
      <div ref={scroll} data-testid="source-page" className={pulse ? 'kp-pulse' : undefined} style={scrollStyle}>
        <div style={{ position: 'relative', margin: '0 auto', background: '#fff', borderRadius: 4, boxShadow: 'var(--sh-page)', width, aspectRatio: `${1 / (ar || 1.414)}` }} aria-label={`${doc.name}, sida ${p}`}>
          {src && <SafeImg key={src} src={src} onError={onError} eager style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', display: 'block', borderRadius: 4 }} />}
          {boxes.map((bx, i) => <Box key={i} bx={bx} pulse={!!pulse} />)}
        </div>
      </div>
      {summary && (
        <div style={{ flex: 'none', padding: '10px 12px', borderTop: '1px solid var(--row)', fontSize: 12, color: 'var(--ink-2)' }} className="ell" title={summary}>{summary}</div>
      )}
    </div>
  )
}

function Box({ bx, pulse }: { bx: ViewBox; pulse: boolean }) {
  const [x, y, w, h] = bx.rect
  const style: React.CSSProperties = {
    position: 'absolute', left: `${x}%`, top: `${y}%`, width: `${w}%`, height: `${h}%`, borderRadius: bx.mark ? '50%' : 3, padding: 0, border: 0,
    background: bx.focus ? 'var(--box-f)' : 'var(--box)',
    outline: bx.focus ? '2px solid var(--box-fbd)' : '1px solid var(--box-bd)',
    zIndex: bx.focus ? 2 : 1,
    animation: bx.focus && pulse ? 'kpPulse 1.1s ease-in-out infinite' : undefined,
    cursor: bx.onClick ? 'pointer' : 'default',
  }
  const tag = bx.tag ? <span style={{ ...tagS, background: bx.focus ? 'var(--ink)' : '#fff', color: bx.focus ? '#fff' : 'var(--ink)' }}>{bx.tag}</span> : null
  if (bx.onClick) return <button className="b" data-box="1" data-focus={bx.focus} aria-label={bx.label} onClick={bx.onClick} style={style}>{tag}</button>
  return <span data-box="1" data-focus={bx.focus} data-mark={bx.mark || undefined} aria-label={bx.label} style={style}>{tag}</span>
}

const clampZ = (z: number) => Math.min(ZMAX, Math.max(ZMIN, Math.round(z * 100) / 100))
const bar: React.CSSProperties = { display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, padding: '10px 12px', borderBottom: '1px solid var(--row)', flex: 'none' }
const ib: React.CSSProperties = { width: 30, height: 30 }
const noteS: React.CSSProperties = { flex: 'none', display: 'flex', alignItems: 'center', gap: 8, padding: '9px 12px', borderBottom: '1px solid var(--row)', fontSize: 12, lineHeight: 1.5 }
const tagS: React.CSSProperties = { position: 'absolute', right: '100%', top: '50%', transform: 'translateY(-50%)', marginRight: 5, font: '500 10.5px/1 var(--font)', fontVariantNumeric: 'tabular-nums', padding: '3px 5px', borderRadius: 4, whiteSpace: 'nowrap', boxShadow: '0 1px 2px rgba(16,24,40,.15)', pointerEvents: 'none' }
const scrollStyle: React.CSSProperties = {
  position: 'relative', overflow: 'auto', flex: '1 1 auto', minHeight: 0,
  backgroundColor: 'rgba(0,0,0,.05)', backgroundImage: 'radial-gradient(#DCDCE2 1px, transparent 1px)', backgroundSize: '14px 14px',
  padding: '14px 14px 14px 40px', overscrollBehavior: 'contain',
}
