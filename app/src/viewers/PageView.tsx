/** Page viewer: webp page with % boxes and hanging tags, zoom, and opening scrolled to the focused box. */
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { Minus, Plus } from 'lucide-react'
import type { Doc, ProjectId, Rect } from '../types/bundle'
import { api, asset, privateSession } from '../projects'
import { SafeImg } from './SafeImg'

/** mark: a ring around a thing that code counted on a drawing. */
export interface ViewBox { rect: Rect; tag?: string; focus: boolean; label: string; onClick?: () => void; mark?: boolean }

interface SheetProps {
  doc: Pick<Doc, 'id' | 'name'>
  p: number
  ar: number
  boxes: ViewBox[]
  focusKey: string
  pulse?: boolean
  /** Share of the viewer's width: 1 is the page as wide as the viewer. */
  zoom: number
}

interface PageProps extends Omit<SheetProps, 'zoom'> {
  header: ReactNode
  /** Buttons before the zoom: the page or reference arrows. */
  nav?: ReactNode
  /** Buttons after the zoom. */
  tail?: ReactNode
  /** A line above the page: a scanned page says so. */
  note?: ReactNode
  defaultZoom: number
}

const ZMIN = 0.6, ZMAX = 4
// where the focused box lands: this far below the top and from the left of the viewer
const TOP = 90, LEFT = 60

export function PageView({ id, doc, p, ...props }: PageProps & { id: ProjectId; doc: Doc }) {
  const src = usePage(asset.page(id, doc.id, p))
  return <PageImage {...props} doc={doc} p={p} src={src} summary={doc.pages[p - 1]?.summary} />
}

/** A page's address. In a private session an <img> cannot send the tab's header, so the page is fetched into the tab;
 * until it is in, and when it is missing or refused, the page is the white sheet with its boxes (D62). */
export function usePage(url: string): string {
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

/** A cited page can be shown before a bundle exists. */
export function PageImage({ summary, onError, header, nav, tail, note, defaultZoom, ...sheet }: PageProps & { src: string; summary?: string; onError?: () => void }) {
  const [zoom, setZoom] = useState(defaultZoom)
  useEffect(() => setZoom(defaultZoom), [sheet.doc.id, defaultZoom])
  const zl = `${Math.round(zoom * 100)} %`

  return (
    <div data-testid="source-viewer" style={{ display: 'flex', flexDirection: 'column', minHeight: 0, flex: '1 1 auto' }}>
      <div style={bar}>
        {header}
        <span style={{ display: 'flex', gap: 4, alignItems: 'center', flex: 'none' }}>
          {nav}
          <button className="ib" style={{ ...ib, marginLeft: nav ? 4 : 0 }} onClick={() => setZoom((z) => clampZ(z / 1.25))} disabled={zoom <= ZMIN + 0.001} aria-label="Zooma ut"><Minus size={14} strokeWidth={1.6} /></button>
          <span className="num" style={{ fontSize: 11.5, minWidth: 38, textAlign: 'center' }}>{zl}</span>
          <button className="ib" style={ib} onClick={() => setZoom((z) => clampZ(z * 1.25))} disabled={zoom >= ZMAX - 0.001} aria-label="Zooma in"><Plus size={14} strokeWidth={1.6} /></button>
          {tail}
        </span>
      </div>
      {note && <div data-testid="source-note" style={noteS}>{note}</div>}
      <PageSheet {...sheet} onError={onError} zoom={zoom} />
      {summary && (
        <div style={{ flex: 'none', padding: '10px 12px', borderTop: '1px solid var(--row)', fontSize: 12, color: 'var(--ink-2)' }} className="ell" title={summary}>{summary}</div>
      )}
    </div>
  )
}

/** The page on its dotted ground at a zoom, with its boxes, scrolled so the focused box, or else the first, sits near the
 * top left with the sheet around it. */
export function PageSheet({ src, onError, doc, p, ar, boxes, focusKey, pulse, zoom }: SheetProps & { src: string; onError?: () => void }) {
  const scroll = useRef<HTMLDivElement>(null)
  const [cw, setCw] = useState(0)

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
  return (
    <div ref={scroll} data-testid="source-page" className={pulse ? 'kp-pulse' : undefined} style={scrollStyle}>
      <div style={{ position: 'relative', margin: '0 auto', background: '#fff', borderRadius: 4, boxShadow: 'var(--sh-page)', width, aspectRatio: `${1 / (ar || 1.414)}` }} aria-label={`${doc.name}, sida ${p}`}>
        {src && <SafeImg key={src} src={src} onError={onError} eager style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', display: 'block', borderRadius: 4 }} />}
        {boxes.map((bx, i) => <Box key={i} bx={bx} pulse={!!pulse} />)}
      </div>
    </div>
  )
}

/** The boxes of one quote. The tag hangs off the leftmost rect, so it sits in the margin rather than over the text. */
export function rectBoxes(rs: Rect[], tag: string, focus: boolean, label: string, onClick?: () => void): ViewBox[] {
  const lead = rs.reduce((a, r, i) => (r[0] < rs[a][0] - 0.5 ? i : a), 0)
  return rs.map((rect, i) => ({ rect, tag: i === lead ? tag : undefined, focus, label, onClick }))
}

/** The boxes in drawing order, dark on top. A tag hidden under a dark box says nothing, so it goes, and a light box on
 * the very spot of another is drawn once: fills laid over each other look picked. */
export function stacked(boxes: ViewBox[]): ViewBox[] {
  const out = boxes.filter((x, i) => x.focus || !boxes.some((y, j) => (y.focus || j < i) && sameRect(y.rect, x.rect)))
  const dark = out.filter((x) => x.focus).map((x) => x.rect)
  for (const x of out) if (!x.focus && x.tag && dark.some((f) => overlap(f, x.rect) > 0.3)) x.tag = undefined
  return out.sort((a, z) => Number(a.focus) - Number(z.focus))
}

/** A ring for each counted thing. */
export const rings = (at: Rect[], focus: boolean): ViewBox[] => at.map((rect, i) => ({ rect, focus, mark: true, label: `${i + 1} av ${at.length}` }))

const sameRect = (a: Rect, b: Rect) => a.every((v, i) => Math.abs(v - b[i]) < 0.05)

function overlap(a: Rect, b: Rect) {
  const w = Math.min(a[0] + a[2], b[0] + b[2]) - Math.max(a[0], b[0])
  const h = Math.min(a[1] + a[3], b[1] + b[3]) - Math.max(a[1], b[1])
  return w > 0 && h > 0 ? (w * h) / Math.min(a[2] * a[3], b[2] * b[3]) : 0
}

function Box({ bx, pulse }: { bx: ViewBox; pulse: boolean }) {
  const [x, y, w, h] = bx.rect
  const style: React.CSSProperties = {
    position: 'absolute', left: `${x}%`, top: `${y}%`, width: `${w}%`, height: `${h}%`, borderRadius: bx.mark ? '50%' : 3, padding: 0, border: 0,
    // a ring is open, so the thing in it can be read
    background: bx.mark ? 'transparent' : bx.focus ? 'var(--box-f)' : 'var(--box)',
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
