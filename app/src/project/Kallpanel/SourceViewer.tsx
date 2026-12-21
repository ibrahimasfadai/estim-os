/** Picks the viewer for the shown ref: PageView (page), DeepZoomView (deepzoom) or TableView (table). */
import { useMemo } from 'react'
import { ChevronLeft, ChevronRight, Maximize2 } from 'lucide-react'
import type { Doc, Rect, Ref } from '../../types/bundle'
import { useProject } from '../context'
import { distinctPlaces, refKey, resolveQuote, samePlace, sameRef } from '../../lib/refs'
import { useLabels, useLines, useOverlaps } from '../../viewers/data'
import { drawingCount, markRect } from '../../lib/marks'
import { HIT, itemsOn, keptPages, stepPage } from '../../viewers/pageIndex'
import { PageView, rectBoxes, stacked, type ViewBox } from '../../viewers/PageView'
import { DeepZoomView } from '../../viewers/DeepZoomView'
import { TableView } from '../../viewers/TableView'
import { StatusGlyph } from '../../ui/StatusGlyph'
import { useOpenInUnderlag } from '../underlag'

export type ViewMode = 'narrow' | 'wide'

/** A page wider than it is tall is a drawing: it opens larger. */
export const isDrawing = (ar: number | undefined) => (ar ?? 1.414) < 1

/** Where a page sits in its document. */
export const pageLabel = (doc: Pick<Doc, 'view' | 'sheet'>, p: number, pages: number) =>
  doc.view === 'table' ? 'Excel-lista' : pages > 1 ? `Sida ${p} av ${pages}` : doc.view === 'deepzoom' || doc.sheet ? 'Ritning, 1 blad' : 'Sida 1 av 1'

/** `refs` are the selection's sources. The arrows step through them one page at a time. */
export function SourceViewer({ shown, refs, mode, pulse }: { shown: Ref; refs: Ref[]; mode: ViewMode; pulse: boolean }) {
  const { id, m, sel, openRef, review, doc: docOf } = useProject()
  const toUnderlag = useOpenInUnderlag()
  const doc = docOf(shown.d)
  const md = m.docs[shown.d]
  const pages = md?.pages ?? doc?.pages.length ?? 1
  const p = Math.min(Math.max(1, shown.p), Math.max(1, pages))
  const fk = `${sel ?? ''}#${refKey(shown)}`
  if (!doc) return null

  // the arrows step between the selection's pages when it has several and the shown one is among them,
  // else between the pages of the document; a private reading keeps only its cited pages
  const steps = distinctPlaces(refs)
  const ri = steps.findIndex((r) => samePlace(r, shown))
  const byRef = ri >= 0 && steps.length > 1
  const drawing = doc.view === 'deepzoom' || isDrawing(md?.ar?.[p - 1])
  const label = byRef ? `Referens ${ri + 1} av ${steps.length} · ${pageLabel(doc, p, pages)}` : pageLabel(doc, p, pages)
  const kept = keptPages(review, doc.id)
  const page = (dir: -1 | 1) => { const n = stepPage(kept, pages, p, dir); return n ? () => openRef({ d: doc.id, p: n }) : null }
  const prev = byRef ? (ri > 0 ? () => openRef(steps[ri - 1]) : null) : page(-1)
  const next = byRef ? (ri < steps.length - 1 ? () => openRef(steps[ri + 1]) : null) : page(1)
  const title = doc.sheet ? `${doc.sheet.code} · ${doc.sheet.title}` : doc.name

  const header = (
    <span style={{ minWidth: 0 }}>
      <span className="ell" style={{ display: 'block', fontSize: 13, fontWeight: 500 }} title={doc.name}>{title}</span>
      <span className="num ell" style={{ display: 'block', fontSize: 11.5, color: 'var(--ink-2)' }}>{label}</span>
    </span>
  )
  const nav = (
    <>
      <button className="ib" style={{ width: 30, height: 30 }} onClick={prev ?? undefined} disabled={!prev} aria-label={byRef ? 'Föregående referens' : 'Föregående sida'}><ChevronLeft size={15} strokeWidth={1.6} /></button>
      <button className="ib" style={{ width: 30, height: 30 }} onClick={next ?? undefined} disabled={!next} aria-label={byRef ? 'Nästa referens' : 'Nästa sida'}><ChevronRight size={15} strokeWidth={1.6} /></button>
    </>
  )
  const full = <button className="ib" style={{ width: 30, height: 30, marginLeft: 4 }} onClick={() => toUnderlag({ ...shown, p }, sel)} aria-label="Öppna hela sidan i Underlag"><Maximize2 size={13} strokeWidth={1.6} /></button>
  const head = <span style={{ display: 'flex', alignItems: 'center', gap: 8, minWidth: 0 }}><span style={{ display: 'flex', gap: 4, flex: 'none' }}>{nav}</span>{header}</span>

  if (doc.view === 'deepzoom') {
    return <DeepZoomView key={doc.id} id={id} doc={doc} header={head} tail={full} codes={shown.sym?.codes} preset={shown.sym?.preset} focusKey={fk} />
  }
  if (doc.view === 'table') {
    return <TableView id={id} doc={doc} header={<>{head}{full}</>} p={p} rows={shown.rows} focusKey={fk} />
  }
  const z = mode === 'narrow' ? (drawing ? 2.4 : 1.35) : (drawing ? 1.8 : 1.05)
  return <PagePane doc={doc} p={p} refs={refs} shown={shown} pulse={pulse} header={header} nav={nav} tail={full} zoom={z} />
}

/** One page with a box for each post that points at it, and the selection's own quotes on it, dark. */
function PagePane({ doc, p, refs, shown, pulse, header, nav, tail, zoom }: { doc: Doc; p: number; refs: Ref[]; shown: Ref; pulse: boolean; header: React.ReactNode; nav: React.ReactNode; tail: React.ReactNode; zoom: number }) {
  const { id, b, m, sel, select } = useProject()
  const md = m.docs[doc.id]
  const lines = useLines(id, doc.id, !!md?.lines)
  const labels = useLabels(id)
  const overlaps = useOverlaps(id)
  const fk = `${sel ?? ''}#${refKey(shown)}`
  const boxes = useMemo<ViewBox[]>(() => {
    const out: ViewBox[] = []
    const rectsOf = (r: Ref): Rect[] => r.r ?? (r.q && lines ? resolveQuote(lines, p, r.q, r.line, r.endLine) ?? [] : [])
    const [sk, sa] = (sel ?? '').split(':')
    for (const it of itemsOn(b, doc.id, p)) {
      if (it.kind !== 'p' || it.key === sel) continue
      const focus = sk === 's' && b.posts.find((x) => x.nr === it.tag)?.sec === sa
      out.push(...rectBoxes(rectsOf(it.ref), it.tag, focus, it.title, focus ? undefined : () => select(it.key, it.ref)))
    }
    // the selection's quotes on this page, dark, the shown one first so the page opens on it; a requirement or a
    // source opened on its own is a hit
    const own = itemsOn(b, doc.id, p).find((it) => it.key === sel)
    const tag = own?.tag ?? HIT
    const label = !own || tag === HIT ? 'Sökträff' : own.kind === 'f' ? 'Flagga' : own.title
    const mine = sk === 's' ? [] : refs.filter((r) => r.d === doc.id && r.p === p && !sameRef(r, shown))
    if (sk !== 's' && shown.d === doc.id && shown.p === p) mine.unshift(shown) // a section's posts are dark already
    for (const r of mine) out.push(...rectBoxes(rectsOf(r), tag, true, label))
    const post = sk === 'p' ? b.posts.find((x) => x.nr === sa) : undefined
    // a line counted on this sheet: a mark on every label code counts for it
    const dup = doc.pages[p - 1]?.duplicateOf
    const sheet = post && labels && overlaps && drawingCount(post, labels, b.docs, overlaps)?.sheets.find((s) => s.d === (dup?.d ?? doc.id) && s.p === (dup?.p ?? p))
    for (const l of sheet?.labels ?? []) {
      l.at.forEach(([x, y], i) => out.push({ rect: markRect(x, y, md?.ar?.[p - 1] ?? 1.414), focus: true, mark: true, label: `${l.label}, ${i + 1} av ${l.at.length}` }))
    }
    return stacked(out)
  }, [doc, md, lines, labels, overlaps, p, sel, b, refs, shown, select])
  const scanned = !!md?.ocr?.includes(p)
  return (
    <PageView id={id} doc={doc} p={p} ar={md?.ar?.[p - 1] ?? 1.414}
      boxes={boxes} focusKey={fk} pulse={pulse} header={header} nav={nav} tail={tail} defaultZoom={zoom}
      note={scanned ? <><StatusGlyph kind="x" />Skannad, svårläst · tolkad ur bilden</> : undefined} />
  )
}
