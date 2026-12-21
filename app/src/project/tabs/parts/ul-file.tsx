// Underlag with one file open (reference design §9 "One file"): the file select, the page arrows and zoom, the page with
// a box for each post, question and risk on it, the legend, and the aside "Sidan" with what the page gave. A private
// reading keeps only its cited pages, so only those open. No thumbnails and no page review (decision B).
import { useState } from 'react'
import { ArrowLeft, ChevronLeft, ChevronRight, Minus, Plus } from 'lucide-react'
import type { Doc, Manifest, ProjectBundle, Ref } from '../../../types/bundle'
import type { GlyphKind } from '../../../ui/level'
import { refsOf, useProject } from '../../context'
import { useFileAt, useGoBack, type Back, type FileAt } from '../../underlag'
import { anbudLists } from '../../../lib/truth'
import { plural } from '../../../lib/format'
import { distinct, refRects, sameRef } from '../../../lib/refs'
import { hitOn, keptPages, stepPage } from '../../../viewers/pageIndex'
import { pageState } from '../../../viewers/status'
import { useLines } from '../../../viewers/data'
import { PageSheet, rectBoxes, stacked, usePage, type ViewBox } from '../../../viewers/PageView'
import { TableView } from '../../../viewers/TableView'
import { DeepZoomView } from '../../../viewers/DeepZoomView'
import { isDrawing, pageLabel } from '../../Kallpanel/SourceViewer'
import { SEL_BG } from './an-ui'
import { StatusGlyph } from '../../../ui/StatusGlyph'
import { asset } from '../../../projects'

/** A file of the select and the page it opens at, null where a private reading keeps none of its pages. */
export interface FileFirst { d: Doc; first: number | null }
/** What a page gave that Underlag names: a post, a question or a risk, with its quotes on the page. */
interface Thing { key: string; tag: string; name: string; kind: 'post' | 'fraga' | 'risk'; refs: Ref[] }
/** What a page gave, as §9 names it. */
type PageKind = 'link' | 'krav' | 'info' | 'scan'

const KIND: Record<PageKind, { name: string; glyph: GlyphKind; line: (n: number) => string }> = {
  link: { name: 'Gav poster', glyph: 'check', line: (n) => `Gav poster · ${plural(n, 'sak', 'saker')} i kalkylen` },
  krav: { name: 'Gav leveranskrav', glyph: 'check-light', line: () => 'Gav leveranskrav · leveranskraven finns under Leveranskrav' },
  info: { name: 'Inget för el', glyph: 'ring', line: () => 'Inget för el' },
  scan: { name: 'Skannad, svårläst', glyph: 'x', line: () => 'Skannad, svårläst · tolkad ur bilden' },
}
const COUNT: [Thing['kind'], string, string][] = [['post', 'post', 'poster'], ['fraga', 'fråga', 'frågor'], ['risk', 'risk', 'risker']]
const MORE = 6
const ZMIN = 0.5, ZMAX = 4

const pagesOf = (m: Manifest, d: Doc) => m.docs[d.id]?.pages ?? d.pages.length

/** The posts, questions and risks that quote a page. A question or a risk is numbered as Frågor och risker numbers it. */
function thingsOn(b: ProjectBundle, d: string, p: number): Thing[] {
  const on = (refs: Ref[]) => refs.filter((r) => r.d === d && r.p === p)
  const out: Thing[] = []
  for (const x of b.posts) {
    const refs = on(distinct([...(x.qtyRefs ?? []), ...x.refs]))
    if (refs.length) out.push({ key: `p:${x.nr}`, tag: x.nr, name: x.name, kind: 'post', refs })
  }
  const lists = anbudLists(b)
  lists.fragor.forEach((it, i) => { const refs = on(it.refs); if (refs.length) out.push({ key: it.sel, tag: `F${i + 1}`, name: it.title, kind: 'fraga', refs }) })
  lists.forbehall.forEach((it, i) => { const refs = on(it.refs); if (refs.length) out.push({ key: it.sel, tag: `R${i + 1}`, name: it.title, kind: 'risk', refs }) })
  return out
}

/** A scanned page whatever it gave, then a page with a post, question or risk, then one with requirements, else nothing for
 * el. */
function kindOf(b: ProjectBundle, m: Manifest, doc: Doc, p: number, things: Thing[]): PageKind {
  if (m.docs[doc.id]?.ocr?.includes(p) || doc.pages[p - 1]?.status === 'image') return 'scan'
  const s = pageState(b, doc, p)
  return things.length || s === 'link' ? 'link' : s === 'krav' ? 'krav' : 'info'
}

export function FileSelect({ files }: { files: FileFirst[] }) {
  const { b, m } = useProject()
  const { at, go } = useFileAt()
  return (
    <label style={{ position: 'relative', display: 'flex', alignItems: 'center', flex: '0 1 440px', minWidth: 0 }}>
      <span style={{ position: 'absolute', width: 1, height: 1, overflow: 'hidden', clip: 'rect(0 0 0 0)' }}>Fil</span>
      <select className="in" data-testid="ul-file" value={at?.d ?? '__all'} onChange={(e) => {
        const f = files.find((x) => x.d.id === e.target.value)
        go(f?.first ? { d: f.d.id, p: f.first } : null)
      }} style={{ width: '100%', height: 38, paddingRight: 34, fontSize: 14, fontWeight: 500, appearance: 'none', WebkitAppearance: 'none', cursor: 'pointer' }}>
        <option value="__all">{`Allt underlag · ${plural(b.files.length, 'fil', 'filer')}`}</option>
        {files.filter((f) => f.first).map(({ d }) => <option key={d.id} value={d.id}>{`${d.name} · ${d.view === 'table' ? 'lista' : plural(pagesOf(m, d), 'sida', 'sidor')}`}</option>)}
      </select>
      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#5F5E6B" strokeWidth="1.8" aria-hidden="true" style={{ position: 'absolute', right: 12, pointerEvents: 'none' }}><path d="M6 9l6 6 6-6" /></svg>
    </label>
  )
}

/** `Tillbaka till {label}` over Underlag after a link from another tab (reference design §7.5). */
export function BackPill({ back }: { back: Back }) {
  const goBack = useGoBack()
  return (
    <button className="b" onClick={() => goBack(back)}
      style={{ position: 'sticky', top: 12, zIndex: 5, display: 'flex', alignItems: 'center', gap: 10, width: 'fit-content', maxWidth: '100%', height: 40, padding: '0 18px', marginBottom: 12, borderRadius: 999, background: 'var(--ink)', color: '#fff', fontSize: 14, fontWeight: 500, boxShadow: '0 6px 18px rgba(23,22,43,.18)' }}>
      <ArrowLeft size={15} strokeWidth={1.8} style={{ flex: 'none' }} /><span className="ell">{`Tillbaka till ${back.label}`}</span>
    </button>
  )
}

export function OneFile({ at, files }: { at: FileAt; files: FileFirst[] }) {
  const { id, b, m, sel, review } = useProject()
  const { hit, go } = useFileAt()
  const doc = b.docs.find((d) => d.id === at.d)!
  const md = m.docs[doc.id]
  const pages = pagesOf(m, doc)
  // a private reading keeps only its cited pages: a page it does not keep opens the next one it keeps
  const kept = keptPages(review, doc.id)
  const asked = Math.min(at.p, pages)
  const p = !kept || kept.includes(asked) ? asked : kept.find((x) => x > asked) ?? kept[kept.length - 1]
  const step = (dir: -1 | 1) => { const n = stepPage(kept, pages, p, dir); return n ? () => go({ d: doc.id, p: n }) : undefined }
  const prev = step(-1), next = step(1)
  const pick = (key: string) => go({ d: doc.id, p }, key)

  // a drawing opens at 150 %, a text page at 100 %; the zoom chosen holds until a page of the other kind
  const fit = doc.view === 'deepzoom' || isDrawing(md?.ar?.[p - 1]) ? 1.5 : 1
  const [zoomed, setZoomed] = useState<{ fit: number; z: number } | null>(null)
  const zoom = zoomed?.fit === fit ? zoomed.z : fit
  const zoomBy = (f: number) => setZoomed({ fit, z: Math.min(ZMAX, Math.max(ZMIN, Math.round(zoom * f * 100) / 100)) })

  const things = thingsOn(b, doc.id, p)
  const kind = kindOf(b, m, doc, p, things)
  const parts = COUNT.flatMap(([k, one, many]) => { const n = things.filter((t) => t.kind === k).length; return n ? [plural(n, one, many)] : [] })
  // the sources to show dark: those of the item picked, and the one a link opened at
  const mine = distinct([...refsOf(b, sel), ...(hit ? [hit] : [])]).filter((r) => r.d === doc.id && r.p === p)
  const fk = `${sel ?? ''}#${p}`

  return (
    <section className="card" data-testid="ul-view" style={{ overflow: 'hidden', display: 'flex', flexWrap: 'wrap' }}>
      <div style={{ flex: '999 1 520px', minWidth: 0, display: 'flex', flexDirection: 'column' }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap', padding: '14px 18px', borderBottom: '1px solid var(--row)' }}>
          <FileSelect files={files} />
          <span style={{ display: 'flex', alignItems: 'center', gap: 6, flex: 'none' }}>
            <button className="ib" style={ib} onClick={prev} disabled={!prev} aria-label="Föregående sida"><ChevronLeft size={16} strokeWidth={1.6} /></button>
            <span className="num" style={{ minWidth: 84, textAlign: 'center', fontSize: 13, color: 'var(--ink-2)' }}>{pageLabel(doc, p, pages)}</span>
            <button className="ib" style={ib} onClick={next} disabled={!next} aria-label="Nästa sida"><ChevronRight size={16} strokeWidth={1.6} /></button>
            {doc.view === 'page' && <>
              <button className="ib" style={{ ...ib, marginLeft: 6 }} onClick={() => zoomBy(1 / 1.25)} disabled={zoom <= ZMIN + 0.001} aria-label="Zooma ut"><Minus size={15} strokeWidth={1.6} /></button>
              <span className="num" style={{ minWidth: 44, textAlign: 'center', fontSize: 13, color: 'var(--ink-2)' }}>{`${Math.round(zoom * 100)} %`}</span>
              <button className="ib" style={ib} onClick={() => zoomBy(1.25)} disabled={zoom >= ZMAX - 0.001} aria-label="Zooma in"><Plus size={15} strokeWidth={1.6} /></button>
            </>}
          </span>
        </div>
        <div style={{ height: '76vh', minHeight: 320, display: 'flex', flexDirection: 'column' }}>
          {doc.view === 'table'
            ? <TableView id={id} doc={doc} p={p} rows={mine.flatMap((r) => r.rows ?? [])} focusKey={fk} />
            : doc.view === 'deepzoom'
              ? <DeepZoomView key={doc.id} id={id} doc={doc} header={null} open={(s, r) => go({ d: r.d, p: r.p }, s, r)} codes={mine.find((r) => r.sym)?.sym?.codes} focusKey={fk} />
              : <Page doc={doc} p={p} things={things} mine={mine} linked={!!hit} zoom={zoom} focusKey={fk} onPick={pick} />}
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '11px 18px', borderTop: '1px solid var(--row)', fontSize: 12.5, color: 'var(--ink-2)' }}>
          <StatusGlyph kind={KIND[kind].glyph} />{`Den här sidan: ${KIND[kind].name}${parts.length ? ` · ${parts.join(', ')}` : ''}`}
        </div>
      </div>
      <aside aria-label="Sidan" style={{ flex: '1 1 260px', maxWidth: '100%', borderLeft: '1px solid var(--row)', minWidth: 0 }}>
        <div style={{ padding: 18, borderBottom: things.length ? '1px solid var(--row)' : undefined }}>
          {doc.pages[p - 1]?.summary && <div style={{ fontSize: 14, fontWeight: 500, lineHeight: 1.45, marginBottom: 10 }}>{doc.pages[p - 1].summary}</div>}
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 12.5, color: 'var(--ink-2)' }}><StatusGlyph kind={KIND[kind].glyph} />{KIND[kind].line(things.length)}</div>
        </div>
        <Things key={`${doc.id}:${p}`} things={things} sel={sel} onPick={pick} />
      </aside>
    </section>
  )
}

/** The page with a box for each thing on it, dark for the item picked, and the item's or the link's own sources as hits
 * where no thing on the page is that item. A box picks its thing. */
function Page({ doc, p, things, mine, linked, zoom, focusKey, onPick }: { doc: Doc; p: number; things: Thing[]; mine: Ref[]; linked: boolean; zoom: number; focusKey: string; onPick: (key: string) => void }) {
  const { id, b, m, sel } = useProject()
  const md = m.docs[doc.id]
  const lines = useLines(id, doc.id, !!md?.lines)
  const src = usePage(asset.page(id, doc.id, p))
  const rectsOf = (r: Ref) => refRects(r, p, lines)
  const [sk, sa] = (sel ?? '').split(':')
  const out: ViewBox[] = []
  // the item a link opened is tagged as the link found it, `!` for a flag and `Träff` for a requirement; one picked here
  // keeps its own tag
  const own = (t: Thing) => t.key === sel && !linked
  for (const t of things) {
    if (t.key === sel && linked) continue
    const focus = own(t) || (sk === 's' && t.kind === 'post' && b.posts.find((x) => x.nr === t.tag)?.sec === sa)
    for (const r of t.refs) out.push(...rectBoxes(rectsOf(r), t.tag, focus, t.name, focus ? undefined : () => onPick(t.key)))
  }
  const drawn = things.filter(own).flatMap((t) => t.refs)
  const { tag, label } = hitOn(b, doc.id, p, sel)
  for (const r of sk === 's' ? [] : mine.filter((r) => !drawn.some((x) => sameRef(x, r)))) out.push(...rectBoxes(rectsOf(r), tag, true, label))
  return <PageSheet src={src} doc={doc} p={p} ar={md?.ar?.[p - 1] ?? 1.414} boxes={stacked(out)} focusKey={focusKey} zoom={zoom} />
}

/** The things on the page, six at first. One picks its box. */
function Things({ things, sel, onPick }: { things: Thing[]; sel: string | null; onPick: (key: string) => void }) {
  const [all, setAll] = useState(false)
  if (!things.length) return null
  return (
    <div style={{ padding: '8px 0 12px' }}>
      {(all ? things : things.slice(0, MORE)).map((t) => (
        <button key={t.key} className="b hov" onClick={() => onPick(t.key)}
          style={{ display: 'grid', gridTemplateColumns: '42px minmax(0,1fr)', gap: 4, alignItems: 'baseline', width: '100%', padding: '8px 18px', textAlign: 'left', fontSize: 13.5, lineHeight: 1.45, ...(t.key === sel ? SEL_BG : null) }}>
          <span className="num" style={{ color: 'var(--ink-2)' }}>{t.tag}</span><span>{t.name}</span>
        </button>
      ))}
      {things.length > MORE && (
        <button className="b" onClick={() => setAll((x) => !x)} style={{ padding: '8px 18px', fontSize: 13, color: 'var(--ink-2)' }}>
          {all ? 'Visa färre' : `Visa ${things.length - MORE} till`}
        </button>
      )}
    </div>
  )
}

const ib: React.CSSProperties = { width: 36, height: 36 }
