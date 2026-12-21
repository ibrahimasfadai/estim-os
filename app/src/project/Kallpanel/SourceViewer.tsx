/** Picks the viewer for the shown ref: PageView (page), DeepZoomView (deepzoom) or TableView (table). */
import { useMemo } from 'react'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import type { Doc, Rect, Ref } from '../../types/bundle'
import { useProject } from '../context'
import { refKey, resolveQuote, sameRef } from '../../lib/refs'
import { machineRead } from '../../lib/truth'
import { useLabels, useLines, useOverlaps } from '../../viewers/data'
import { drawingCount, markRect } from '../../lib/marks'
import { itemsOn } from '../../viewers/pageIndex'
import { PageView, type ViewBox } from '../../viewers/PageView'
import { DeepZoomView } from '../../viewers/DeepZoomView'
import { TableView } from '../../viewers/TableView'

export type ViewMode = 'narrow' | 'wide' | 'full'

export function SourceViewer({ shown, refs, mode, pulse }: { shown: Ref; refs: Ref[]; mode: ViewMode; pulse: boolean }) {
  const { id, b, m, sel, openRef, doc: docOf } = useProject()
  const doc = docOf(shown.d)
  const md = m.docs[shown.d]
  const pages = md?.pages ?? doc?.pages.length ?? 1
  const p = Math.min(Math.max(1, shown.p), Math.max(1, pages))
  const fk = `${sel ?? ''}#${refKey(shown)}`
  if (!doc) return null

  // A contradiction shown wide or in full screen: both pages side by side.
  if (mode !== 'narrow' && sel?.startsWith('f:') && b.flags.find((f) => `f:${f.id}` === sel)?.kind === 'motstrid') {
    const pagesOnly = refs.filter((r) => docOf(r.d)?.view === 'page')
    const distinct = pagesOnly.filter((r, i) => pagesOnly.findIndex((x) => x.d === r.d && x.p === r.p) === i)
    if (distinct.length >= 2 && docOf(shown.d)?.view === 'page') {
      const a = pagesOnly.find((r) => sameRef(r, shown)) ?? distinct.find((r) => r.d === shown.d && r.p === shown.p) ?? distinct[0]
      const z = distinct.find((r) => r !== a && !(r.d === a.d && r.p === a.p))!
      return (
        <div style={{ display: 'flex', flex: '1 1 auto', minHeight: 0 }}>
          {[a, z].map((r, i) => {
            const d = docOf(r.d)!
            const n = m.docs[r.d]?.pages ?? d.pages.length
            return (
              <div key={i} style={{ flex: '1 1 0', minWidth: 0, display: 'flex', flexDirection: 'column', borderLeft: i ? '1px solid var(--row)' : undefined }}>
                <PagePane doc={d} p={r.p} pages={n} refs={refs} shown={r} pulse={pulse && sameRef(r, shown)} thumbs={false} zoom={(m.docs[r.d]?.ar?.[r.p - 1] ?? 1.414) < 1 ? 2 : mode === 'full' ? 1.0 : 1.25} baseMax={640}
                  header={<Title name={d.name} title={d.name} sub={n > 1 ? `Sida ${r.p} av ${n}` : 'Sida 1 av 1'} active={r.d === shown.d && r.p === shown.p} onClick={() => openRef(r)} />} />
              </div>
            )
          })}
        </div>
      )
    }
  }

  // prev/next: between the selection's refs when there are several and the shown one is among them, else between pages
  const ri = refs.findIndex((r) => sameRef(r, shown))
  const ri2 = ri >= 0 ? ri : refs.findIndex((r) => r.d === shown.d && r.p === shown.p)
  const byRef = ri2 >= 0 && refs.length > 1
  const pageLabel = doc.view === 'table' ? 'Excel-lista' : pages > 1 ? `Sida ${p} av ${pages}` : doc.view === 'deepzoom' || doc.type.toLowerCase().includes('ritning') ? 'Ritning, 1 blad' : 'Sida 1 av 1'
  const label = byRef ? `${pageLabel} · Referens ${ri2 + 1} av ${refs.length}` : pageLabel // the page first: a narrow panel cuts the end
  const prev = byRef ? (ri2 > 0 ? () => openRef(refs[ri2 - 1]) : null) : p > 1 ? () => openRef({ d: doc.id, p: p - 1 }) : null
  const next = byRef ? (ri2 < refs.length - 1 ? () => openRef(refs[ri2 + 1]) : null) : p < pages ? () => openRef({ d: doc.id, p: p + 1 }) : null
  const title = doc.sheet ? `${doc.sheet.code} · ${doc.sheet.title}` : doc.name
  const sub = doc.sheet && (doc.sheet.size || doc.sheet.scale) ? `${label} · ${[doc.sheet.size, doc.sheet.scale].filter(Boolean).join(' ')}` : label

  const header = (
    <span style={{ display: 'flex', alignItems: 'center', gap: 8, minWidth: 0, flex: '1 1 auto' }}>
      {(prev || next || pages > 1 || byRef) && (
        <span style={{ display: 'flex', gap: 4, flex: 'none' }}>
          <button className="ib" style={{ width: 30, height: 30 }} onClick={prev ?? undefined} disabled={!prev} aria-label={byRef ? 'Föregående referens' : 'Föregående sida'}><ChevronLeft size={15} strokeWidth={1.6} /></button>
          <button className="ib" style={{ width: 30, height: 30 }} onClick={next ?? undefined} disabled={!next} aria-label={byRef ? 'Nästa referens' : 'Nästa sida'}><ChevronRight size={15} strokeWidth={1.6} /></button>
        </span>
      )}
      <Title name={doc.name} title={title} sub={sub} />
    </span>
  )

  if (doc.view === 'deepzoom') {
    return <DeepZoomView key={doc.id} id={id} doc={doc} header={header} codes={shown.sym?.codes} preset={shown.sym?.preset} focusKey={fk} />
  }
  if (doc.view === 'table') {
    return <TableView id={id} doc={doc} header={header} p={p} rows={shown.rows} focusKey={fk} />
  }
  const drawing = (md?.ar?.[p - 1] ?? 1.414) < 1
  const z = mode === 'narrow' ? (drawing ? 2.2 : 1.35) : mode === 'wide' ? (drawing ? 1.6 : 1.05) : (drawing ? 1.6 : 1.1)
  return <PagePane doc={doc} p={p} pages={pages} refs={refs} shown={shown} pulse={pulse} header={header} zoom={z} baseMax={mode === 'full' ? 820 : 760} thumbs />
}

function Title({ name, title, sub, active, onClick }: { name: string; title: string; sub: string; active?: boolean; onClick?: () => void }) {
  const inner = (
    <>
      <span className="ell" style={{ display: 'block', fontSize: 13, fontWeight: 500 }} title={name}>{title}</span>
      <span className="num ell" style={{ display: 'block', fontSize: 12, color: 'var(--ink-2)' }}>{sub}</span>
    </>
  )
  if (!onClick) return <span style={{ minWidth: 0 }}>{inner}</span>
  return <button className="b" onClick={onClick} aria-pressed={active} style={{ minWidth: 0, flex: '1 1 auto', paddingLeft: 8, boxShadow: active ? 'inset 3px 0 0 #5E8A70' : undefined }}>{inner}</button>
}

/** One page with the boxes of everything that points at it; the selection is focused. */
function PagePane({ doc, p, pages, refs, shown, pulse, header, zoom, baseMax, thumbs }: { doc: Doc; p: number; pages: number; refs: Ref[]; shown: Ref; pulse: boolean; header: React.ReactNode; zoom: number; baseMax: number; thumbs: boolean }) {
  const { id, b, m, sel, select, openRef, review } = useProject()
  const md = m.docs[doc.id]
  const lines = useLines(id, doc.id, !!md?.lines)
  const labels = useLabels(id)
  const overlaps = useOverlaps(id)
  const fk = `${sel ?? ''}#${refKey(shown)}`
  const boxes = useMemo<ViewBox[]>(() => {
    const out: ViewBox[] = []
    const rectsOf = (r: Ref): Rect[] => r.r ?? (r.q && lines ? resolveQuote(lines, p, r.q, r.line, r.endLine) ?? [] : [])
    const [sk, sa] = (sel ?? '').split(':')
    let covered = false
    for (const it of itemsOn(b, doc.id, p)) {
      if (it.key === sel) {
        // every quote of the selection on this page: the shown one is the highlight, a click on another shows it
        for (const r of refsOnPage(refs, doc.id, p)) {
          const here = sameRef(r, shown)
          if (here) covered = true
          pushRects(out, rectsOf(r), it.tag, here, it.title, here ? undefined : () => openRef(r))
        }
        continue
      }
      const focus = sk === 's' && it.kind === 'p' && b.posts.find((x) => x.nr === it.tag)?.sec === sa
      pushRects(out, rectsOf(it.ref), it.tag, focus, it.title, focus ? undefined : () => select(it.key, it.ref))
    }
    // a line counted on this sheet: a mark on every label code counts for it
    const post = sk === 'p' ? b.posts.find((x) => x.nr === sa) : undefined
    const dup = doc.pages[p - 1]?.duplicateOf
    const sheet = post && labels && overlaps && drawingCount(post, labels, b.docs, overlaps)?.sheets.find((s) => s.d === (dup?.d ?? doc.id) && s.p === (dup?.p ?? p))
    for (const l of sheet?.labels ?? []) {
      l.at.forEach(([x, y], i) => out.push({ rect: markRect(x, y, md?.ar?.[p - 1] ?? 1.414), focus: true, mark: true, label: `${l.label}, ${i + 1} av ${l.at.length}` }))
    }
    if (!covered && shown.d === doc.id && shown.p === p && (shown.q || shown.r)) {
      const tag = shown.label && shown.label.length <= 10 ? shown.label : sel ? tagOf(sel) : 'Träff'
      pushRects(out, rectsOf(shown), tag, true, 'Markerad rad')
    }
    // a tag hidden under the focused box says nothing: drop it
    const foc = out.filter((x) => x.focus).map((x) => x.rect)
    for (const x of out) if (!x.focus && x.tag && foc.some((f) => overlap(f, x.rect) > 0.3)) x.tag = undefined
    return out.sort((a, z) => Number(a.focus) - Number(z.focus)) // focused on top
  }, [doc, md, lines, labels, overlaps, p, sel, b, refs, shown, select, openRef])
  return (
    <PageView id={id} b={b} doc={doc} p={p} pages={pages} ar={md?.ar?.[p - 1] ?? 1.414} arOf={(n) => md?.ar?.[n - 1] ?? 1.414}
      boxes={boxes} focusKey={fk} pulse={pulse} header={header} quote={shown.d === doc.id && shown.p === p ? shown.q : undefined} note={machineRead(m, doc.id, p)} defaultZoom={zoom} baseMax={baseMax}
      onPage={(n) => openRef({ d: doc.id, p: n })} thumbs={thumbs && !review} />
  )
}

/** The tag hangs off the leftmost rect, so it sits in the margin rather than over the text. */
function pushRects(out: ViewBox[], rs: Rect[], tag: string, focus: boolean, label: string, onClick?: () => void) {
  if (!rs.length) return
  const lead = rs.reduce((a, r, i) => (r[0] < rs[a][0] - 0.5 ? i : a), 0)
  rs.forEach((rc, i) => out.push({ rect: rc, tag: i === lead ? tag : undefined, focus, label, onClick }))
}

function overlap(a: Rect, b: Rect) {
  const w = Math.min(a[0] + a[2], b[0] + b[2]) - Math.max(a[0], b[0])
  const h = Math.min(a[1] + a[3], b[1] + b[3]) - Math.max(a[1], b[1])
  return w > 0 && h > 0 ? (w * h) / Math.min(a[2] * a[3], b[2] * b[3]) : 0
}

function refsOnPage(refs: Ref[], d: string, p: number) { return refs.filter((r) => r.d === d && r.p === p) }

function tagOf(sel: string) {
  const [k, a] = sel.split(':')
  if (k === 'p') return a
  if (k === 'f') return '!'
  return '·'
}
