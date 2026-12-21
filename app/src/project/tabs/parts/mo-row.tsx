// Owner: U2. Moment: one post row and its expanded detail (Main.dc.html tabKalk 622–633, Källpanel post card 1146–1190).
import { useState, type CSSProperties } from 'react'
import { FileText, MessageSquare, ScanSearch, RotateCcw } from 'lucide-react'
import { refsOf, useProject } from '../../context'
import { chipNames, distinct, refKey, refLabel } from '../../../lib/refs'
import type { Post, Ref } from '../../../types/bundle'
import type { PostCalc } from '../../../types/calc'
import { fmtNum, fmtT } from '../../../lib/format'
import { setOverride, clearOverride, setNote } from '../../../state/store'
import { LevelChip } from '../../../ui/LevelChip'
import { NormChip } from '../../../ui/NormChip'
import { UNKNOWN, calculationHint, noSourceText, origin, sourceLabel, unknownQty } from '../../../lib/truth'
import { MiniChip, fmtH1, fmtQ } from './ov-shared'
import { NumInput } from './mo-input'
import { drawingCount } from '../../../lib/marks'
import { API } from '../../../projects'
import { useGuides, useLabels, useOverlaps } from '../../../viewers/data'
import { GuideMark } from './an-ui'
import { useMe } from '../../../app/me'
import { takes } from '../../review'

export const GRID = '36px minmax(0,1fr) 96px 66px 116px'
export const gridRow = (extra: CSSProperties = {}): CSSProperties => ({ display: 'grid', gridTemplateColumns: GRID, gap: 10, alignItems: 'start', width: '100%', ...extra })

export const fmtRate = (t: number) => { const v = Math.round(t * 1000) / 10; return (v < 0 ? '−' : '') + fmtNum(Math.abs(v), Number.isInteger(v) ? 0 : 1) }
const qUnit = (q: number, unit: string) => `${fmtQ(q)} ${unit}`

/** "825 st × 0,55 h = 453,8 h" and friends. */
export function formulaText(p: Post, c: PostCalc): string {
  if (p.lvl === 'EXT') return p.note || 'Ingår inte i timmarna'
  if (p.pctOf) return `${fmtRate(c.t)} % av ${fmtH1(c.q ?? 0)} h = ${fmtH1(c.hRaw)} h`
  if (unknownQty(c)) return origin(c.lvl, c.q)?.label ?? UNKNOWN
  if (c.q == null) return 'Mängd saknas i underlaget'
  const approx = c.lvl === 'SM' ? '≈ ' : ''
  const tail = c.lvl === 'SM' ? ', utanför totalen' : ''
  if (p.unit === 'h' && c.t === 1) return `${approx}${fmtH1(c.q)} h${tail}`
  const pre = c.qSrc === 'formula' && p.formula?.label ? `${p.formula.label} = ` : ''
  return `${approx}${pre}${qUnit(c.q, p.unit)} × ${fmtT(c.t)} h = ${fmtH1(c.hRaw)} h${tail}`
}

export function useRefText() {
  const { doc } = useProject()
  return (r: Ref) => refLabel(r, (d) => doc(d)?.short ?? d, (d) => doc(d)?.pages.length ?? 0)
}

/** The drawing ref for "Visa på ritningen": qFrom first, else the first ref with symbols. */
export function drawingRef(p: Post): Ref | null {
  if (p.qFrom) return { d: p.qFrom.doc, p: 1, sym: { codes: p.qFrom.codes } }
  const r = [...(p.qtyRefs ?? []), ...p.refs].find((x) => x.sym)
  return r ?? null
}

export function PostRow({ p, open }: { p: Post; open: boolean }) {
  const { id, b, calc, st, select, fold, edits } = useProject()
  const refText = useRefText()
  const c = calc.posts[p.nr]
  const note = st.notes?.[p.nr]
  const labels = useLabels(id)
  const overlaps = useOverlaps(id)
  const guide = useGuides(id)?.posts[p.nr]?.[0]
  if (!c) return null
  const short = (d: string) => b.docs.find((x) => x.id === d)?.short ?? d
  const code = labels && overlaps && c.q != null ? drawingCount(p, labels, b.docs, overlaps)?.code ?? null : null
  const toggle = () => (open ? fold('s:' + p.sec) : select('p:' + p.nr))
  const unknown = unknownQty(c)
  const hoursTxt = p.lvl === 'EXT' || unknown ? '–' : c.q == null ? '–' : (c.lvl === 'SM' ? '≈ ' : '') + fmtH1(c.hRaw)
  const qtyTxt = p.pctOf ? `${fmtH1(c.q ?? 0)} h` : unknown ? UNKNOWN : c.q == null ? '–' : (c.lvl === 'SM' ? '≈ ' : '') + fmtQ(c.q)
  const srcRefs = [...(p.qtyRefs ?? []), ...p.refs].filter((r) => !(p.qFrom && r.sym && r.d === p.qFrom.doc))
  const srcTxt = srcRefs.length ? [...new Set(srcRefs.map(refText))].slice(0, 3).join(' · ') : ''
  const noSrc = noSourceText(p)
  const stripe = open ? 'inset 3px 0 0 var(--ink)' : `inset 3px 0 0 ${c.lvl === 'I' || c.lvl === 'SC' ? '#4A4870' : c.lvl === 'B' ? '#5E8A70' : c.lvl === 'R' ? '#B4CBBC' : c.lvl === 'SM' ? '#D39484' : c.lvl === 'A' ? '#D6BFA0' : 'transparent'}`

  return (
    <div style={{ borderBottom: '1px solid var(--row)' }}>
      <div role="button" tabIndex={0} aria-expanded={open} data-testid={`post-${p.nr}`} className="hov" onClick={toggle}
        onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggle() } }}
        style={gridRow({ padding: '13px 16px', cursor: 'pointer', boxShadow: stripe, background: open ? 'var(--soft)' : undefined })}>
        <span className="num" style={{ fontSize: 13, lineHeight: '19px', color: 'var(--ink-2)' }}>{p.nr}</span>
        <span style={{ minWidth: 0 }}>
          <span style={{ display: 'block', fontSize: 14, lineHeight: '19px' }}>{p.name}</span>
          {!open && <span className="num" style={{ display: 'block', fontSize: 12.5, lineHeight: 1.45, marginTop: 3, color: 'var(--ink)', whiteSpace: 'normal' }}>{formulaText(p, c)}</span>}
          {(p.qFrom || srcTxt || noSrc) && (
            <span style={{ display: 'flex', alignItems: 'center', gap: 6, marginTop: 4, minWidth: 0, flexWrap: 'wrap' }}>
              {p.qFrom && c.q != null && c.qSrc === 'qFrom' && (
                <span className="num" style={{ display: 'inline-flex', alignItems: 'center', gap: 5, height: 22, padding: '0 8px', borderRadius: 999, background: 'var(--R-bg)', color: 'var(--R-fg)', fontSize: 12 }}>
                  <ScanSearch size={12} strokeWidth={1.6} />{qUnit(c.q, p.unit)} · räknad ur {short(p.qFrom.doc)}
                </span>
              )}
              {srcTxt && <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5, fontSize: 12, color: 'var(--ink-2)', minWidth: 0 }}><FileText size={12} strokeWidth={1.6} style={{ flex: 'none' }} /><span className="ell">{srcTxt}</span></span>}
              {noSrc && <span data-testid={`nosrc-${p.nr}`} style={{ fontSize: 12, color: 'var(--ink-2)' }}>{noSrc}</span>}
            </span>
          )}
          {!open && note && (
            <span data-testid={`note-row-${p.nr}`} style={{ display: 'flex', alignItems: 'baseline', gap: 6, marginTop: 4, fontSize: 12.5, lineHeight: 1.45 }}>
              <MessageSquare size={12} strokeWidth={1.6} style={{ flex: 'none', position: 'relative', top: 1 }} />
              <span style={{ minWidth: 0, overflowWrap: 'anywhere', whiteSpace: 'pre-wrap', display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden' }}>{note}</span>
            </span>
          )}
        </span>
        <span className="num" style={{ textAlign: 'right', fontSize: 13.5, lineHeight: '19px' }}>
          {p.pctOf
            ? (p.editableRate && edits === 'all'
              ? <NumInput value={Math.round(c.t * 1000) / 10} format={(v) => fmtNum(v, Number.isInteger(v) ? 0 : 1)} width={42} suffix="%" testId={`rate-${p.nr}`} label={`Andel för ${p.nr}`}
                  onCommit={(v) => setOverride(id, p.nr, { t: v == null ? undefined : v / 100 })} style={{ height: 28, marginTop: -5 }} />
              : `${fmtRate(c.t)} %`)
            : <>{guide && c.q != null && !c.qOverridden && !unknown && <><GuideMark sel={'p:' + p.nr} why={guide} /> </>}{qtyTxt} <span style={{ color: 'var(--ink-2)', fontSize: 13 }}>{p.unit}</span></>}
          {code !== null && code !== c.q && <span data-testid={`drawn-${p.nr}`} title={`Koden räknar ${fmtQ(code)} på ritningen`} style={{ display: 'block', fontSize: 12, lineHeight: 1.45, marginTop: 3, color: 'var(--S-fg)' }}>ritningen {fmtQ(code)}</span>}
        </span>
        <span className="num" style={{ textAlign: 'right', fontSize: 13.5, lineHeight: '19px', fontWeight: 500, color: c.inTotal ? 'var(--ink)' : 'var(--ink-2)' }}>{hoursTxt}</span>
        <span style={{ display: 'flex', minHeight: 19, alignItems: 'center', paddingLeft: 6 }}><LevelChip lvl={c.lvl} q={c.q} title={calculationHint(c.lvl, b.qualityReview, p.nr)} /></span>
      </div>
      {open && <PostDetail p={p} c={c} />}
    </div>
  )
}

function PostDetail({ p, c }: { p: Post; c: PostCalc }) {
  const { id, b, st, select, edits, review, correct } = useProject()
  const refText = useRefText()
  const note = st.notes?.[p.nr]
  const me = useMe((s) => s.me?.email)
  const rp = review?.posts.find((x) => x.nr === p.nr)
  const original = rp?.original
  // A private reading takes a new quantity for a post that counts and is not a share (api/review.py, decide).
  const quantity = edits === 'all' || (edits === 'quantity' && p.unit !== '%' && !!rp?.included)
  // Its last correction of the post says who changed it; a change is "av dig" only when it is the person's own.
  const mine = !review || review.history.findLast((e) => e.nr === p.nr)?.who === me
  const undo = edits === 'all' ? () => clearOverride(id, p.nr) : edits === 'quantity' && rp && takes(rp, original) ? () => correct(p.nr, original) : null
  const [writing, setWriting] = useState(false)
  const draw = drawingRef(p)
  const short = (d: string) => b.docs.find((x) => x.id === d)?.short ?? d
  const counted = b.qualityReview?.calculations?.[p.nr] && new Set(p.qtyRefs?.map(refKey))
  const scopeRefs = p.refs.filter((r) => !r.sym && !counted?.has(refKey(r)))
  const noSrc = noSourceText(p)
  const qtyRefs = [...(p.qtyRefs ?? []), ...p.refs.filter((r) => r.sym)]
  const lab: CSSProperties = { color: 'var(--ink-2)', lineHeight: '24px', fontSize: 13 }
  const names = chipNames(refsOf(b, 'p:' + p.nr), refText) // the same names as in the Källpanel
  const chipRow = (rs: Ref[]) => (
    <span style={{ display: 'flex', flexWrap: 'wrap', gap: 6, minWidth: 0 }}>
      {distinct(rs).map((r, i) => <MiniChip key={i} onClick={() => select('p:' + p.nr, r)} title={r.q}>{names.get(refKey(r)) ?? refText(r)}</MiniChip>)}
    </span>
  )
  return (
    <div style={{ padding: '4px 16px 18px 66px', background: 'var(--soft)', boxShadow: 'inset 3px 0 0 var(--ink)' }} onClick={(e) => e.stopPropagation()}>
      <div className="num" style={{ fontSize: 15, fontWeight: 500, lineHeight: 1.4 }}>{formulaText(p, c)}</div>
      {(p.norm || p.add) && <div style={{ marginTop: 10 }}><NormChip norm={p.norm} add={p.add} /></div>}

      <div style={{ display: 'grid', gridTemplateColumns: '92px minmax(0,1fr)', gap: '8px 12px', marginTop: 14, fontSize: 13.5, alignItems: 'start' }}>
        {scopeRefs.length > 0 && <><span style={lab}>{sourceLabel()}</span>{chipRow(scopeRefs)}</>}
        {noSrc && <><span style={lab}>Källa</span><span style={{ lineHeight: '24px' }}>{noSrc}</span></>}
        {(p.qFrom || qtyRefs.length > 0 || p.formula || p.estimate) && (
          <>
            <span style={lab}>Antalet</span>
            <span style={{ display: 'flex', flexDirection: 'column', gap: 6, minWidth: 0 }}>
              {p.qFrom && <span style={{ lineHeight: '24px' }}>{c.qSrc === 'qFrom' ? `${qUnit(c.q ?? 0, p.unit)} räknade ur ${short(p.qFrom.doc)}` : `Räknas ur ${short(p.qFrom.doc)}`} · {p.qFrom.codes.join(', ')}</span>}
              {p.formula && <span style={{ lineHeight: '24px' }}>{p.formula.label}{c.formulaQ != null ? ` = ${qUnit(c.formulaQ, p.unit)}` : ''}</span>}
              {p.estimate && <span style={{ lineHeight: 1.45 }}>Uppskattat {fmtQ(p.estimate.lo)}–{fmtQ(p.estimate.hi)} {p.unit}. {p.estimate.basis}</span>}
              {qtyRefs.length > 0 && chipRow(qtyRefs)}
            </span>
          </>
        )}
        {p.pctOf && <><span style={lab}>Räknas på</span><span style={{ lineHeight: '24px' }}>{p.pctOf.label}</span></>}
        {p.basis && <><span style={lab}>Bedömning</span><span style={{ lineHeight: 1.5, paddingTop: 2 }}>{p.basis}</span></>}
        {p.ingar && <><span style={lab}>Ingår</span><span style={{ lineHeight: 1.5, paddingTop: 2 }}>{p.ingar}</span></>}
        {p.note && p.lvl !== 'EXT' && <><span style={lab}>Notering</span><span style={{ lineHeight: 1.5, paddingTop: 2, color: 'var(--ink-2)' }}>{p.note}</span></>}
        {writing && <><label htmlFor={`note-text-${p.nr}`} style={lab}>Kommentar</label><NoteForm p={p} text={note ?? ''} onDone={() => setWriting(false)} /></>}
        {note && !writing && (
          <>
            <span style={lab}>Kommentar</span>
            <span data-testid={`note-${p.nr}`} style={{ minWidth: 0, lineHeight: 1.5, paddingTop: 2, overflowWrap: 'anywhere', whiteSpace: 'pre-wrap' }}>
              {note}
              <span style={{ display: 'flex', flexWrap: 'wrap', gap: '4px 14px', marginTop: 2, fontSize: 12.5, color: 'var(--ink-2)' }}>
                {st.by?.notes?.[p.nr] && <span data-testid={`note-by-${p.nr}`}>{st.by.notes[p.nr]}</span>}
                {edits === 'all' && <button className="b" onClick={() => setWriting(true)} style={link}>Ändra</button>}
                {edits === 'all' && <button className="b" onClick={() => setNote(id, p.nr, null)} style={link}>Ta bort</button>}
              </span>
            </span>
          </>
        )}
      </div>

      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '10px 22px', marginTop: 16 }}>
        {!p.pctOf && p.lvl !== 'EXT' && (
          <>
            {quantity && <label style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 13.5 }}>
              <span style={{ color: 'var(--ink-2)' }}>Mängd</span>
              <NumInput value={c.q} format={fmtQ} width={88} suffix={p.unit} testId={`qty-${p.nr}`} label={`Mängd för ${p.nr}`} placeholder="Fyll i" missing={c.q == null || c.lvl === 'SM'}
                onCommit={(v) => correct(p.nr, v)} />
            </label>}
            {edits === 'all' && <label style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 13.5 }}>
              <span style={{ color: 'var(--ink-2)' }}>Tid per {p.unit === 'h' ? 'timme' : p.unit}</span>
              <NumInput value={c.t} format={fmtT} width={72} suffix="h" testId={`time-${p.nr}`} label={`Tid per enhet för ${p.nr}`}
                onCommit={(v) => setOverride(id, p.nr, { t: v == null ? undefined : v })} />
            </label>}
          </>
        )}
        {c.overridden && mine && (undo ? (
          <button className="b" data-testid={`changed-${p.nr}`} onClick={undo} style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 13, color: 'var(--ink)' }}>
            <RotateCcw size={14} strokeWidth={1.6} />Ändrad av dig · Återställ
          </button>
        ) : <span data-testid={`changed-${p.nr}`} style={{ fontSize: 13 }}>Ändrad av dig</span>)}
        {!note && !writing && edits === 'all' && <button className="b" onClick={() => setWriting(true)} style={{ ...link, fontSize: 13 }}>Skriv kommentar</button>}
        {draw && (
          <button className="btnp" data-testid="show-on-drawing" onClick={() => select('p:' + p.nr, draw)} style={{ height: 36, padding: '0 16px', fontSize: 13.5, marginLeft: 'auto' }}>
            <ScanSearch size={16} strokeWidth={1.6} />Visa på ritningen
          </button>
        )}
      </div>
    </div>
  )
}

const link: CSSProperties = { color: 'var(--ink-2)', textDecoration: 'underline', textUnderlineOffset: 3 }

/** The estimator's comment on a post, written or changed. Removing it is Ta bort, so an empty one is not saved. */
function NoteForm({ p, text: was, onDone }: { p: Post; text: string; onDone: () => void }) {
  const { id } = useProject()
  const [text, setText] = useState(was)
  return (
    <form onSubmit={(e) => { e.preventDefault(); if (text.trim()) { setNote(id, p.nr, text.trim()); onDone() } }} style={{ minWidth: 0 }}>
      <textarea id={`note-text-${p.nr}`} className="in" autoFocus rows={2} value={text} onChange={(e) => setText(e.target.value)}
        style={{ display: 'block', width: '100%', maxWidth: 560, height: 'auto', padding: '8px 12px', fontSize: 14, lineHeight: 1.45, resize: 'vertical' }} />
      {API && <span style={{ display: 'block', marginTop: 4, fontSize: 12.5, color: 'var(--ink-2)' }}>Alla som öppnar projektet ser kommentaren.</span>}
      <span style={{ display: 'flex', gap: 8, marginTop: 8 }}>
        <button className="btnp" type="submit" disabled={!text.trim()} style={{ height: 34, fontSize: 13.5 }}>Spara</button>
        <button className="btn" type="button" onClick={onDone} style={{ height: 34, fontSize: 13.5 }}>Avbryt</button>
      </span>
    </form>
  )
}
