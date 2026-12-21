// Owner: U3. Underlag on a result whose pages code counted (truth.ts hasCoverage): the files that could not be read,
// those whose drawing pages were read from the picture and those read from the picture with no text on any page, then
// every document page by page with what the page gave and the requirements on it that no post takes, and the
// estimator's reports of what is missing.
import { useMemo, useState } from 'react'
import type { Doc, Krav, PageInfo, ProjectBundle, Ref } from '../../../types/bundle'
import { useProject } from '../../context'
import { reportMissing, type Missing } from '../../../state/store'
import { fmtH, fmtNum, plural } from '../../../lib/format'
import { kravKey, machineRead, unreadFiles } from '../../../lib/truth'
import { allEmpty, fileRows, type FileRow } from '../../../app/reading'
import { StatusGlyph } from '../../../ui/StatusGlyph'
import { keptPages } from '../../../viewers/pageIndex'

const GRID = '52px minmax(0,1fr) 120px 170px'
const BY: [keyof NonNullable<PageInfo['by']>, string][] = [['posts', 'poster'], ['krav', 'krav'], ['flags', 'noteringar'], ['other', 'övrigt']]
const row: React.CSSProperties = { display: 'grid', gridTemplateColumns: GRID, gap: 14, alignItems: 'start', padding: '12px 18px', borderBottom: '1px solid var(--row)' }
const quiet: React.CSSProperties = { fontSize: 13, color: 'var(--ink-2)' }
const clamp2: React.CSSProperties = { display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden' }

/** Where a report of something missing was made from: a page, or the whole result. */
export type At = { d?: string; p?: number }
/** `first` is the page a document opens at, null where a private reading keeps none of its pages. */
export interface DocTotals { d: Doc; n: number; h: number; first: number | null }

/** The requirements that no post takes, by the page of their first quote ("D1:3"); a duplicate page's on its original. */
export function openByPage(b: Pick<ProjectBundle, 'krav' | 'docs'>): Map<string, Krav[]> {
  const out = new Map<string, Krav[]>()
  for (const k of b.krav) {
    const r = k.refs[0]
    if (!r || kravKey(k) !== 'utan') continue
    const o = b.docs.find((d) => d.id === r.d)?.pages[r.p - 1]?.duplicateOf ?? { d: r.d, p: r.p }
    const at = `${o.d}:${o.p}`
    out.set(at, [...(out.get(at) ?? []), k])
  }
  return out
}

export function Receipt({ b, docs, at, setAt, onOpen, onKrav }: { b: ProjectBundle; docs: DocTotals[]; at: At | null; setAt: (a: At | null) => void; onOpen: (r: Ref) => void; onKrav: (k: Krav) => void }) {
  const { id, files, st, doc, edits } = useProject()
  const unread = fileRows(unreadFiles(files)), pictures = fileRows((files ?? []).filter((f) => f.ocr_drawings)), groups = b.unrendered ?? []
  const empty = fileRows((files ?? []).filter(allEmpty))
  const nUnread = unread.length + groups.reduce((a, u) => a + u.files, 0)
  const reports = Object.entries(st.missing ?? {})
  // a requirement row signed "Stämmer inte" on Leveranskrav says what is missing too
  const wrong = b.krav.flatMap((k) => { const v = st.signoff?.[k.id]; return v && !v.ok ? [{ k, text: v.text }] : [] })
  const open = useMemo(() => openByPage(b), [b])
  const save = (m: Missing) => { reportMissing(id, m); setAt(null) }
  const n = reports.length + wrong.length
  return (
    <>
      {at && !at.d && <MissingForm at={at} onSave={save} onCancel={() => setAt(null)} />}
      {n > 0 && <>
        <SubHead id="ul-missing" title="Rapporterat som saknas" count={plural(n, 'rapport', 'rapporter')} />
        {reports.map(([k, m]) => (
          <div key={k} data-testid="missing-report" style={{ display: 'grid', gridTemplateColumns: '12px minmax(0,1fr) auto', gap: 10, alignItems: 'baseline', padding: '10px 18px', borderBottom: '1px solid var(--row)', fontSize: 14 }}>
            <StatusGlyph kind="x" />
            <span style={{ minWidth: 0, overflowWrap: 'anywhere' }}>{m.text}</span>
            {m.d && m.p ? <button className="b" onClick={() => onOpen({ d: m.d!, p: m.p! })} style={{ ...quiet, whiteSpace: 'nowrap' }}>{doc(m.d)?.short ?? m.d} s. {m.p}</button> : <span style={quiet}>Hela underlaget</span>}
          </div>
        ))}
        {wrong.map(({ k, text }) => (
          <div key={k.id} data-testid={`missing-krav-${k.id}`} style={{ display: 'grid', gridTemplateColumns: '12px minmax(0,1fr) auto', gap: 10, alignItems: 'baseline', padding: '10px 18px', borderBottom: '1px solid var(--row)', fontSize: 14 }}>
            <StatusGlyph kind="x" />
            <span style={{ minWidth: 0, overflowWrap: 'anywhere' }}>{text}<span style={{ display: 'block', ...quiet, marginTop: 2 }}>Stämmer inte: {k.text}</span></span>
            <button className="b" onClick={() => onKrav(k)} style={{ ...quiet, whiteSpace: 'nowrap' }}>Leveranskrav</button>
          </div>
        ))}
      </>}

      {nUnread > 0 && <div id="ul-unread" style={{ scrollMarginTop: 16 }}>
        <SubHead title="Filer som inte kunde läsas" count={plural(nUnread, 'fil', 'filer')} />
        {unread.map((r) => <FileAsk key={r.name} r={r} glyph="x" testid="ul-unread-file" />)}
        {groups.map((u, i) => (
          <div key={i} data-testid="ul-unread-row" style={{ display: 'grid', gridTemplateColumns: 'minmax(0,1fr) 120px minmax(0,2fr)', gap: 14, alignItems: 'center', padding: '12px 18px', borderBottom: '1px solid var(--row)' }}>
            <span style={{ fontSize: 14 }}>{u.label}</span>
            <span className="num" style={{ fontSize: 13 }}>{plural(u.files, 'fil', 'filer')}</span>
            <span style={{ display: 'grid', gridTemplateColumns: '12px minmax(0,1fr)', gap: 8, alignItems: 'center', fontSize: 13 }}><StatusGlyph kind="ring" />{u.note}</span>
          </div>
        ))}
      </div>}
      {pictures.length > 0 && <div id="ul-pictures" style={{ scrollMarginTop: 16 }}>
        <SubHead title="Ritningar med texten som bild" count={plural(pictures.length, 'fil', 'filer')} />
        {pictures.map((r) => <FileAsk key={r.name} r={r} glyph="half" testid="ul-picture-file" />)}
      </div>}
      {empty.length > 0 && <div id="ul-empty" style={{ scrollMarginTop: 16 }}>
        <SubHead title="Filer där ingen text hittades" count={plural(empty.length, 'fil', 'filer')} />
        {empty.map((r) => <FileAsk key={r.name} r={r} glyph="half" testid="ul-empty-file" />)}
      </div>}

      <div style={{ ...row, padding: '22px 18px 10px', fontSize: 12.5, color: 'var(--ink-2)', borderBottom: '1px solid var(--head)' }}>
        <span>Sida</span><span>Innehåll</span><span>Rader kopplade</span><span>Citat</span>
      </div>
      {docs.map((t) => (
        <div key={t.d.id}>
          <button className={t.first ? 'b hov' : 'b'} data-testid={`ul-doc-${t.d.id}`} disabled={!t.first} onClick={() => t.first && onOpen({ d: t.d.id, p: t.first })}
            style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 16, width: '100%', padding: '16px 18px 10px', borderBottom: '1px solid var(--row)', background: 'var(--sechead)' }}>
            <span style={{ minWidth: 0 }}>
              <span className="ell" style={{ display: 'block', fontSize: 14.5, fontWeight: 500 }} title={t.d.name}>{t.d.name}</span>
              <span className="ell" style={{ display: 'block', fontSize: 12.5, color: 'var(--ink-2)', marginTop: 2 }}>{t.d.type}</span>
            </span>
            <span className="num" style={quiet}>{plural(t.d.pages.length, 'sida', 'sidor')} · {plural(t.n, 'post', 'poster')}{t.n ? ` · ${fmtH(t.h)} h` : ''}</span>
          </button>
          {t.d.pages.map((pg, i) => (
            <Page key={i} d={t.d} p={i + 1} pg={pg} open={open.get(`${t.d.id}:${i + 1}`) ?? []} onOpen={onOpen} onKrav={onKrav} onReport={edits === 'all' ? () => setAt({ d: t.d.id, p: i + 1 }) : undefined}
              form={at?.d === t.d.id && at.p === i + 1 ? <MissingForm at={at} onSave={save} onCancel={() => setAt(null)} /> : null} />
          ))}
        </div>
      ))}
    </>
  )
}

function Page({ d, p, pg, open, onOpen, onKrav, onReport, form }: { d: Doc; p: number; pg: PageInfo; open: Krav[]; onOpen: (r: Ref) => void; onKrav: (k: Krav) => void; onReport?: () => void; form: React.ReactNode }) {
  const { doc, m, target, review } = useProject()
  // a private reading keeps only its cited pages: an uncited page shows what it gave as text and opens nothing
  const opens = (r: Ref) => keptPages(review, r.d)?.includes(r.p) ?? true
  const num = <span className="num" style={{ fontSize: 13, color: 'var(--ink-2)' }}>s. {p}</span>
  const on = target?.d === d.id && target.p === p
  if (pg.duplicateOf) {
    const o = pg.duplicateOf
    return (
      <div data-testid={`ul-page-${d.id}-${p}`} style={{ ...row, padding: '8px 18px' }}>
        {num}
        <Opens to={opens(o) ? () => onOpen({ d: o.d, p: o.p }) : undefined} style={{ ...quiet, gridColumn: '2 / 5', textAlign: 'left' }}>
          Samma text som {o.d === d.id ? '' : `${doc(o.d)?.short ?? o.d} `}s. {o.p}, räknas där
        </Opens>
      </div>
    )
  }
  const lines = pg.lines ?? 0, used = pg.used ?? 0
  const note = lines ? machineRead(m, d.id, p) : m.docs[d.id]?.ocr?.includes(p) ? 'Sidan är en bild, och maskinläsningen hittade ingen text på den.' : null
  const by = BY.filter(([k]) => pg.by?.[k])
  const quotes = by.reduce((a, [k]) => a + (pg.by?.[k] ?? 0), 0)
  const go = opens({ d: d.id, p }) ? () => onOpen({ d: d.id, p }) : undefined
  return (
    <>
      <div className={go ? 'hov' : undefined} data-testid={`ul-page-${d.id}-${p}`} style={{ ...row, ...(on ? { background: 'rgba(23,22,43,.045)', boxShadow: 'inset 2px 0 0 var(--ink)' } : null) }}>
        <Opens to={go} style={{ lineHeight: '20px' }}>{num}</Opens>
        <span style={{ minWidth: 0 }}>
          <Opens to={go} style={{ display: 'block', width: '100%', fontSize: 14, lineHeight: '20px', ...(pg.summary ? {} : quiet) }}>
            {pg.summary || (lines ? '–' : 'Ingen text på sidan')}
          </Opens>
          {note && <span data-testid="ul-page-note" style={{ display: 'block', marginTop: 4, ...quiet, fontSize: 12.5 }}>{note}</span>}
          {open.length > 0 && <span style={{ display: 'block', marginTop: 8 }}>
            <span style={{ display: 'block', fontSize: 12.5, color: 'var(--ink-2)', marginBottom: 2 }}>{open.length === 1 ? 'Leveranskrav utan post' : `${fmtNum(open.length)} leveranskrav utan post`}</span>
            {open.map((k) => (
              <button key={k.id} className="b" data-testid={`ul-open-${k.id}`} onClick={() => onKrav(k)}
                style={{ display: 'grid', gridTemplateColumns: '12px minmax(0,1fr)', gap: 8, alignItems: 'baseline', width: '100%', padding: '3px 0', fontSize: 13, lineHeight: 1.45, textAlign: 'left' }}>
                <StatusGlyph kind="half" /><span style={clamp2}>{k.text}</span>
              </button>
            ))}
          </span>}
        </span>
        <span className="num" style={{ fontSize: 13, lineHeight: '20px' }}>
          {lines ? <>
            <span style={{ display: 'block' }}>{fmtNum(used)} av {fmtNum(lines)}</span>
            <span style={{ display: 'flex', marginTop: 6, height: 4, width: 96, borderRadius: 2, background: 'rgba(23,22,43,.08)', overflow: 'hidden' }}>
              <span style={{ width: `${(100 * used) / lines}%`, background: 'rgba(23,22,43,.6)' }} />
            </span>
          </> : <span style={quiet}>–</span>}
        </span>
        <span style={{ fontSize: 13, lineHeight: '20px' }}>
          <span className="num" style={{ display: 'block', ...(quotes ? {} : quiet) }}>{quotes ? plural(quotes, 'citat', 'citat') : 'Inga citat'}</span>
          {by.length > 0 && <span style={{ display: 'block', fontSize: 12.5, color: 'var(--ink-2)', fontVariantNumeric: 'tabular-nums' }}>{by.map(([k, l]) => `${l} ${fmtNum(pg.by![k])}`).join(' · ')}</span>}
          {onReport && <button className="b hov-show" data-testid={`ul-report-${d.id}-${p}`} onClick={onReport} style={{ display: 'block', marginTop: 4, fontSize: 12.5, color: 'var(--ink-2)', textDecoration: 'underline', textUnderlineOffset: 3 }}>Något saknas</button>}
        </span>
      </div>
      {form}
    </>
  )
}

/** A button that opens a page, or the same text where the page does not open. */
function Opens({ to, style, children }: { to?: () => void; style: React.CSSProperties; children: React.ReactNode }) {
  return to ? <button className="b" onClick={to} style={style}>{children}</button> : <span style={{ display: 'block', ...style }}>{children}</span>
}

function MissingForm({ at, onSave, onCancel }: { at: At; onSave: (m: Missing) => void; onCancel: () => void }) {
  const { doc } = useProject()
  const [text, setText] = useState('')
  const where = at.d && at.p ? ` på ${doc(at.d)?.short ?? at.d} s. ${at.p}` : ''
  return (
    <form data-testid="missing-form" onSubmit={(e) => { e.preventDefault(); if (text.trim()) onSave({ text: text.trim(), ...(at.d && at.p ? { d: at.d, p: at.p } : {}) }) }}
      style={{ padding: '14px 18px 16px', borderBottom: '1px solid var(--row)', background: 'var(--sechead)' }}>
      <label htmlFor="missing-text" style={{ display: 'block', fontSize: 14, fontWeight: 500 }}>Vad saknas{where}?</label>
      <span style={{ display: 'block', fontSize: 12.5, color: 'var(--ink-2)', marginTop: 2 }}>Sparas med resultatet.</span>
      <textarea id="missing-text" className="in" autoFocus rows={3} value={text} onChange={(e) => setText(e.target.value)}
        style={{ display: 'block', width: '100%', maxWidth: 640, height: 'auto', marginTop: 10, padding: '10px 12px', fontSize: 14, lineHeight: 1.45, resize: 'vertical' }} />
      <span style={{ display: 'flex', gap: 8, marginTop: 10 }}>
        <button className="btnp" type="submit" disabled={!text.trim()} style={{ height: 36, fontSize: 13.5 }}>Spara</button>
        <button className="btn" type="button" onClick={onCancel} style={{ height: 36, fontSize: 13.5 }}>Avbryt</button>
      </span>
    </form>
  )
}

/** A file of the file check and what to do about it. */
function FileAsk({ r, glyph, testid }: { r: FileRow; glyph: 'x' | 'half'; testid: string }) {
  return (
    <div data-testid={testid} style={{ display: 'grid', gridTemplateColumns: 'minmax(0,1fr) minmax(0,1.4fr)', gap: 14, alignItems: 'baseline', padding: '12px 18px', borderBottom: '1px solid var(--row)' }}>
      <span style={{ fontSize: 14, overflowWrap: 'anywhere' }}>{r.name}</span>
      <span style={{ display: 'grid', gridTemplateColumns: '12px minmax(0,1fr)', gap: 8, alignItems: 'baseline', fontSize: 13, lineHeight: 1.45 }}><StatusGlyph kind={glyph} />{r.text}</span>
    </div>
  )
}

export function SubHead({ id, title, count }: { id?: string; title: string; count: string }) {
  return (
    <div id={id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', padding: '22px 18px 10px', borderBottom: '1px solid var(--head)', scrollMarginTop: 16 }}>
      <span style={{ fontSize: 14, fontWeight: 500 }}>{title}</span>
      <span className="num" style={{ fontSize: 12.5, color: 'var(--ink-2)' }}>{count}</span>
    </div>
  )
}
