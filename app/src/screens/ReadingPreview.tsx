import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { ChevronDown, ChevronUp, FileText } from 'lucide-react'
import type { Preview } from '../app/preview'
import { documentNames } from '../lib/docnames'
import { fmtNum, plural } from '../lib/format'
import { api, previewPage, privateSession } from '../projects'
import { PageImage } from '../viewers/PageView'

const FIRST = 5
const count = new Intl.NumberFormat('sv-SE', { maximumSignificantDigits: 17 })
type Source = Preview['rows'][number]['refs'][number]

export function ReadingPreview({ preview }: { preview: Preview }) {
  return <>
    <PreviewList preview={preview} kind="tallies" />
    <PreviewList preview={preview} kind="requirements" />
  </>
}

/** Each list can grow in group order as earlier groups finish. Keep an open page with its quote. */
function PreviewList({ preview, kind }: { preview: Preview; kind: 'tallies' | 'requirements' }) {
  const [limit, setLimit] = useState(FIRST)
  const [expanded, setExpanded] = useState<Set<string>>(new Set())
  const { processed, total, docs } = preview
  const counts = kind === 'tallies'
  const rows = counts ? preview.tallies : preview.rows
  if (!rows?.length) return null
  const title = counts ? 'Preliminära mängder' : 'Preliminär kravlista'
  const size = (n: number) => counts ? plural(n, 'rad', 'rader') : `${fmtNum(n)} krav`
  const prose = documentNames(docs, new Set(docs.filter((d) => d.printed).map((d) => d.id)))
  const copies = new Map<string, number>()
  const items = rows.map((row) => {
    const content = 'text' in row ? row.text : [row.what, row.n, row.how, row.countSource]
    const identity = JSON.stringify([content, row.refs.map((r) => [r.d, r.p, r.line, r.endLine, r.q])])
    const n = copies.get(identity) ?? 0
    copies.set(identity, n + 1)
    const key = identity + n
    const refs = row.refs.map((source, i) => ({ source, id: key + ':' + i }))
    const pinned = refs.some((r) => expanded.has(r.id))
    return { row, key, refs, pinned }
  })
  const visible = items.filter((item, i) => i < limit || item.pinned)
  const hidden = items.slice(limit).filter((item) => !item.pinned)
  const more = Math.min(hidden.length, 20)
  const nextLimit = more ? items.indexOf(hidden[more - 1]) + 1 : FIRST
  const toggle = (id: string) => setExpanded((was) => {
    const next = new Set(was)
    if (next.has(id)) next.delete(id); else next.add(id)
    return next
  })
  return (
    <section className="card" data-testid={`${kind}-preview`} aria-label={title}
      style={{ width: '100%', maxWidth: 700, padding: '22px clamp(16px, 4vw, 28px) 18px', overflowWrap: 'anywhere' }}>
      <div style={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', flexWrap: 'wrap', gap: 4 }}>
        <h3 style={{ margin: 0, fontSize: 15.5, fontWeight: 500 }}>{title}</h3>
        {(counts || !preview.tallies?.length) &&
          <span className="num lbl">Läst {fmtNum(processed)} av {plural(total, 'sida', 'sidor')}</span>}
      </div>
      <p className="lbl" style={{ margin: '4px 0 14px' }}>{size(rows.length)} hittills. {counts
        ? 'Citaten finns i underlaget. Antalen är inte bekräftade och kan ändras.'
        : 'Citaten är kontrollerade mot underlaget. Listan kan ändras.'}</p>
      <ul style={{ padding: 0, margin: 0, listStyle: 'none' }}>
        {visible.map(({ row, key, refs }) => (
          <li key={key} style={{ borderTop: '1px solid var(--row)', padding: '14px 0' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 6, fontSize: 14.5, fontWeight: 500 }}>
              <span>{prose('text' in row ? row.text : row.what)}</span>
              {'n' in row && (row.n === null ? <span>Okänt antal</span> :
                <span><span className="lbl">Föreslaget antal</span> <span className="num">{count.format(row.n)}</span></span>)}
            </div>
            {'how' in row && <div style={{ fontSize: 14, marginTop: 4, color: 'var(--ink-2)' }}>{prose(row.how)}</div>}
            {'countSource' in row && row.n !== null && <div className="lbl" style={{ marginTop: 8 }}>
              {row.countSource ? 'Angiven antalskälla' : 'Ingen särskild antalskälla. Kontrollera mängden i underlaget.'}
            </div>}
            {refs.map(({ source, id }) => <Citation key={id} source={source} url={previewPage(preview, source.d, source.p)} version={preview.version} open={expanded.has(id)} toggle={() => toggle(id)} />)}
          </li>
        ))}
      </ul>
      {(more > 0 || limit > FIRST) && (
        <button className="btn" onClick={() => setLimit(nextLimit)} style={{ height: 36, fontSize: 13.5 }}>
          {more > 0 ? <>Visa {size(more)} till <ChevronDown size={15} /></> : <>Visa färre <ChevronUp size={15} /></>}
        </button>
      )}
    </section>
  )
}

export function Citation({ source: r, url, version, open, toggle }: { source: Source; url: string; version: string; open: boolean; toggle: () => void }) {
  const [missing, setMissing] = useState(false)
  const [image, setImage] = useState<string>()
  const src = privateSession() ? image : url
  useEffect(() => {
    if (!open || missing || !privateSession()) return
    const controller = new AbortController()
    let object: string | undefined
    void api(url, { signal: AbortSignal.any([controller.signal, AbortSignal.timeout(15_000)]) }).then(async response => {
      if (!response.ok) throw new Error('page unavailable')
      const data = await response.blob()
      if (controller.signal.aborted) return
      object = URL.createObjectURL(data)
      setImage(object)
    }).catch(() => { if (!controller.signal.aborted) setMissing(true) })
    return () => {
      controller.abort()
      if (object) URL.revokeObjectURL(object)
      setImage(undefined)
    }
  }, [open, missing, url])
  const viewer = useRef<HTMLDivElement>(null)
  const inView = useRef(false)
  useLayoutEffect(() => {
    const page = viewer.current
    if (!page || !open) return
    page.scrollIntoView({ block: 'nearest' })
    const observer = new IntersectionObserver(([entry]) => { inView.current = entry.intersectionRatio >= 0.5 }, { threshold: 0.5 })
    observer.observe(page)
    return () => { observer.disconnect(); inView.current = false }
  }, [open])
  // Before the observer sees the new layout, it still tells which page the estimator was reading.
  useLayoutEffect(() => {
    if (inView.current) viewer.current?.scrollIntoView({ block: 'nearest' })
  }, [version])
  // PDF images are rendered in parallel. A quote can arrive before its page.
  useEffect(() => {
    if (!open || !missing) return
    const timer = setTimeout(() => setMissing(false), 2000)
    return () => clearTimeout(timer)
  }, [open, missing])
  return (
    <>
      <blockquote style={{ margin: '8px 0 4px', borderLeft: '2px solid var(--B-bd)', paddingLeft: 10, fontSize: 14, color: 'var(--ink-2)', whiteSpace: 'pre-line' }}>”{r.q}”</blockquote>
      {r.ocr && <p className="lbl" style={{ margin: '4px 0' }}>Texten är maskinläst. Kontrollera citatet på sidan.</p>}
      <button className="b hovp" aria-expanded={open} onClick={() => { toggle(); setMissing(false) }}
        style={{ display: 'inline-flex', alignItems: 'center', maxWidth: '100%', gap: 6, fontSize: 13, padding: '6px 8px', borderRadius: 8, background: open ? 'var(--chip)' : undefined }}>
        <FileText size={15} style={{ flex: 'none' }} />
        <span>{r.name} · sida {fmtNum(r.p)}</span>
        {open ? <ChevronUp size={14} style={{ flex: 'none' }} /> : <ChevronDown size={14} style={{ flex: 'none' }} />}
      </button>
      {open && (
        <div ref={viewer} style={{ display: 'flex', height: 'min(60vh, 500px)', border: '1px solid var(--border)', borderRadius: 12, marginTop: 6, overflow: 'hidden' }}>
          {missing || !src ? <span className="lbl" role="status" style={{ margin: 'auto' }}>Väntar på sidan…</span> :
            <PageImage doc={{ id: r.d, name: r.name }} p={r.p} ar={r.ar} src={src} onError={() => setMissing(true)}
              header={<span className="lbl">Sida {fmtNum(r.p)}</span>} defaultZoom={1}
              boxes={r.boxes.map((rect) => ({ rect, focus: true, label: 'Citat i underlaget' }))} focusKey={r.q} />}
        </div>
      )}
    </>
  )
}
