// Under a selected row of Leveranskrav, on the local server only (edits === 'all'): the estimator's sign-off. The
// row's posts open in the Källpanel from their chips, so nothing else opens here.
import { useState } from 'react'
import type { Krav } from '../../../types/bundle'
import { useProject } from '../../context'
import { signOff, type Signoff } from '../../../state/store'
import { StatusGlyph } from '../../../ui/StatusGlyph'

const quiet = { fontSize: 13, color: 'var(--ink-2)' } as const

export const KravDetail = ({ k }: { k: Krav }) => (
  <div data-testid={`krav-detail-${k.id}`} style={{ padding: '0 20px 16px 20px' }}><SignOff k={k} /></div>
)

function SignOff({ k }: { k: Krav }) {
  const { id, st } = useProject()
  const v = st.signoff?.[k.id]
  const by = st.by?.signoff?.[k.id]
  const [writing, setWriting] = useState(false)
  const [text, setText] = useState('')
  const set = (x: Signoff | null) => { signOff(id, k.id, x); setWriting(false); setText('') }
  const field = `signoff-text-${k.id}`

  if (v) {
    return (
      <div data-testid={`signoff-${k.id}`} style={{ display: 'flex', alignItems: 'baseline', gap: 10, marginTop: 12, fontSize: 14 }}>
        <StatusGlyph kind={v.ok ? 'check' : 'x'} />
        <span style={{ fontWeight: 500, flex: 'none' }}>{v.ok ? 'Stämmer' : 'Stämmer inte'}</span>
        {!v.ok && <span style={{ minWidth: 0, overflowWrap: 'anywhere' }}>{v.text}</span>}
        {by && <span data-testid={`signoff-by-${k.id}`} style={{ ...quiet, flex: 'none' }}>{by}</span>}
        <button className="b" onClick={() => set(null)} style={{ marginLeft: 'auto', fontSize: 13, textDecoration: 'underline', textUnderlineOffset: 3 }}>Ångra</button>
      </div>
    )
  }
  if (writing) {
    return (
      <form onSubmit={(e) => { e.preventDefault(); if (text.trim()) set({ ok: false, text: text.trim() }) }} style={{ marginTop: 12 }}>
        <label htmlFor={field} style={{ display: 'block', fontSize: 14, fontWeight: 500 }}>Vad saknas?</label>
        <textarea id={field} className="in" autoFocus rows={2} value={text} onChange={(e) => setText(e.target.value)}
          style={{ display: 'block', width: '100%', height: 'auto', marginTop: 8, padding: '9px 12px', fontSize: 14, lineHeight: 1.45, resize: 'vertical' }} />
        <span style={{ display: 'flex', gap: 8, marginTop: 8 }}>
          <button className="btnp" type="submit" disabled={!text.trim()} style={{ height: 34, fontSize: 13.5 }}>Spara</button>
          <button className="btn" type="button" onClick={() => setWriting(false)} style={{ height: 34, fontSize: 13.5 }}>Avbryt</button>
        </span>
      </form>
    )
  }
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginTop: 12, flexWrap: 'wrap' }}>
      <button className="btn" onClick={() => set({ ok: true })} style={{ height: 34, fontSize: 13.5 }}><StatusGlyph kind="check" />Stämmer</button>
      <button className="btn" onClick={() => setWriting(true)} style={{ height: 34, fontSize: 13.5 }}><StatusGlyph kind="x" />Stämmer inte</button>
    </div>
  )
}
