/** A post's quantity in the Källpanel (reference design §19, shots 066 and 069), and the estimator's comment on it. */
import { useState, type CSSProperties, type ReactNode } from 'react'
import type { Post } from '../../types/bundle'
import { useProject } from '../context'
import { takes } from '../review'
import { useMe } from '../../app/me'
import { API } from '../../projects'
import { clearOverride, setNote, setOverride } from '../../state/store'
import { fmtT } from '../../lib/format'
import { UNKNOWN, unknownQty } from '../../lib/truth'
import { fmtQ } from '../tabs/parts/ov-shared'
import { NumInput } from '../tabs/parts/mo-input'

/**
 * "Mängd" with a field that saves on Enter or blur and reverts on Escape, for whoever may change it, and the figure
 * alone for anyone else; on a run this browser keeps, the time per unit beside it. Then what the post includes, and
 * "Ändrad av dig" with Återställ after the person's own change.
 */
export function Quantity({ p }: { p: Post }) {
  const { id, calc, review, edits, correct } = useProject()
  const me = useMe((s) => s.me?.email)
  const c = calc.posts[p.nr]
  if (!c) return null
  const rp = review?.posts.find((x) => x.nr === p.nr)
  const original = rp?.original
  // A private reading takes a new quantity for a post that counts and is not a share (api/review.py, decide).
  const typed = edits === 'all' || (edits === 'quantity' && p.unit !== '%' && !!rp?.included)
  // Its last correction of the post says who changed it; a change is "av dig" only when it is the person's own.
  const mine = !review || review.history.findLast((e) => e.nr === p.nr)?.who === me
  const undo = edits === 'all' ? () => clearOverride(id, p.nr) : edits === 'quantity' && rp && takes(rp, original) ? () => correct(p.nr, original) : null
  const counted = !p.pctOf && p.lvl !== 'EXT'
  const changed = c.overridden && mine
  if (!counted && !p.ingar && !changed) return null
  const missing = c.q == null || c.lvl === 'SM'
  const figure = unknownQty(c) ? UNKNOWN : c.q == null ? '–' : (c.lvl === 'SM' ? '≈ ' : '') + fmtQ(c.q)
  return (
    <div style={{ marginTop: 14, borderTop: '1px solid var(--row)', paddingTop: 12, fontSize: 13 }}>
      {counted && (
        <Line label="Mängd">
          {typed
            ? <NumInput value={c.q} format={fmtQ} width={100} testId={`qty-${p.nr}`} label={`Mängd för ${p.nr}`} placeholder={missing ? 'Saknas' : 'Fyll i'} missing={missing}
                onCommit={(v) => correct(p.nr, v)} style={{ height: 34 }} />
            : <span className="num" data-testid={`qty-${p.nr}`} style={{ fontSize: 13.5 }}>{figure}</span>}
          <span style={unit}>{p.unit}</span>
        </Line>
      )}
      {counted && edits === 'all' && (
        <Line label={`Tid per ${p.unit === 'h' ? 'timme' : p.unit}`} top>
          <NumInput value={c.t} format={fmtT} width={100} testId={`time-${p.nr}`} label={`Tid per enhet för ${p.nr}`}
            onCommit={(v) => setOverride(id, p.nr, { t: v == null ? undefined : v })} style={{ height: 34 }} />
          <span style={unit}>h</span>
        </Line>
      )}
      {p.ingar && <div style={{ marginTop: 8, lineHeight: 1.5 }}>Ingår: {p.ingar}</div>}
      {changed && (
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, marginTop: 8, color: 'var(--ink-2)' }}>
          <span data-testid={`changed-${p.nr}`}>Ändrad av dig</span>
          {undo && <button className="b" onClick={undo} style={{ color: 'var(--ink)', fontWeight: 500 }}>Återställ</button>}
        </div>
      )}
    </div>
  )
}

function Line({ label, top, children }: { label: string; top?: boolean; children: ReactNode }) {
  return (
    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, marginTop: top ? 8 : 0 }}>
      <span style={{ fontWeight: 500 }}>{label}</span>
      <span style={{ display: 'flex', alignItems: 'center', gap: 8 }}>{children}</span>
    </div>
  )
}

const unit: CSSProperties = { fontSize: 12, fontWeight: 500, color: 'var(--ink-2)', background: 'var(--chip)', boxShadow: 'inset 0 0 0 1px #E8E8EC', borderRadius: 6, padding: '3px 8px' }
const link: CSSProperties = { color: 'var(--ink-2)', textDecoration: 'underline', textUnderlineOffset: 3 }

/** The estimator's comment on a post, written, changed and removed on a run this browser keeps. */
export function Comment({ p }: { p: Post }) {
  const { id, st, edits } = useProject()
  const note = st.notes?.[p.nr]
  const [writing, setWriting] = useState(false)
  if (!note && edits !== 'all') return null
  if (writing) return (
    <div style={{ marginTop: 12, fontSize: 13 }}>
      <label htmlFor={`note-text-${p.nr}`} style={{ display: 'block', color: 'var(--ink-2)', marginBottom: 6 }}>Kommentar</label>
      <NoteForm p={p} text={note ?? ''} onDone={() => setWriting(false)} />
    </div>
  )
  if (!note) return <button className="b" onClick={() => setWriting(true)} style={{ ...link, display: 'block', marginTop: 12, fontSize: 13 }}>Skriv kommentar</button>
  return (
    <div style={{ marginTop: 12, fontSize: 13 }}>
      <span style={{ display: 'block', color: 'var(--ink-2)' }}>Kommentar</span>
      <span data-testid={`note-${p.nr}`} style={{ display: 'block', minWidth: 0, lineHeight: 1.5, marginTop: 2, overflowWrap: 'anywhere', whiteSpace: 'pre-wrap' }}>
        {note}
        <span style={{ display: 'flex', flexWrap: 'wrap', gap: '4px 14px', marginTop: 2, fontSize: 12.5, color: 'var(--ink-2)' }}>
          {st.by?.notes?.[p.nr] && <span data-testid={`note-by-${p.nr}`}>{st.by.notes[p.nr]}</span>}
          {edits === 'all' && <button className="b" onClick={() => setWriting(true)} style={link}>Ändra</button>}
          {edits === 'all' && <button className="b" onClick={() => setNote(id, p.nr, null)} style={link}>Ta bort</button>}
        </span>
      </span>
    </div>
  )
}

/** Removing a comment is Ta bort, so an empty one is not saved. */
function NoteForm({ p, text: was, onDone }: { p: Post; text: string; onDone: () => void }) {
  const { id } = useProject()
  const [text, setText] = useState(was)
  return (
    <form onSubmit={(e) => { e.preventDefault(); if (text.trim()) { setNote(id, p.nr, text.trim()); onDone() } }} style={{ minWidth: 0 }}>
      <textarea id={`note-text-${p.nr}`} className="in" autoFocus rows={2} value={text} onChange={(e) => setText(e.target.value)}
        style={{ display: 'block', width: '100%', height: 'auto', padding: '8px 12px', fontSize: 14, lineHeight: 1.45, resize: 'vertical' }} />
      {API && <span style={{ display: 'block', marginTop: 4, fontSize: 12.5, color: 'var(--ink-2)' }}>Alla som öppnar projektet ser kommentaren.</span>}
      <span style={{ display: 'flex', gap: 8, marginTop: 8 }}>
        <button className="btnp" type="submit" disabled={!text.trim()} style={{ height: 34, fontSize: 13.5 }}>Spara</button>
        <button className="btn" type="button" onClick={onDone} style={{ height: 34, fontSize: 13.5 }}>Avbryt</button>
      </span>
    </form>
  )
}
