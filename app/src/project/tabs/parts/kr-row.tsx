// The open row of Leveranskrav: each post that takes the row with what a person needs to judge whether it covers the
// row, and the sign-off. The row's own quote opens in the Källpanel, and so does each source of a post.
import { useState } from 'react'
import type { Krav, Post } from '../../../types/bundle'
import { useProject } from '../../context'
import { signOff, type Signoff } from '../../../state/store'
import { needsLine, noSourceText, origin } from '../../../lib/truth'
import { fmtNum } from '../../../lib/format'
import { postFormula } from '../../Kallpanel/ContextCard'
import { StatusGlyph } from '../../../ui/StatusGlyph'
import { RefLink } from './an-ui'
import { chipNames, distinct, refKey, refLabel } from '../../../lib/refs'

const quiet = { fontSize: 13, color: 'var(--ink-2)' } as const

export function KravDetail({ k }: { k: Krav }) {
  const { b, edits } = useProject()
  const posts = (k.posts ?? []).map((nr) => b.posts.find((p) => p.nr === nr)).filter((p): p is Post => !!p)
  const head = posts.length ? (posts.length === 1 ? 'Posten som tar raden' : `${posts.length} poster tar raden`)
    : needsLine(k) ? 'Ingen post i kalkylen tar raden.' : 'Ingen post tar raden. Raden bedöms för sig.'
  return (
    <div data-testid={`krav-detail-${k.id}`} style={{ padding: '0 20px 16px 20px' }}>
      <div style={{ ...quiet, padding: '10px 0 4px', borderTop: '1px solid var(--row)' }}>{head}</div>
      {posts.map((p) => <Line key={p.nr} p={p} />)}
      {edits === 'all' && <SignOff k={k} />}
    </div>
  )
}

function Line({ p }: { p: Post }) {
  const { calc, openRef, doc } = useProject()
  const pc = calc.posts[p.nr]
  const formula = postFormula(p, pc)
  const qty = [formula, origin(pc?.lvl ?? p.lvl, pc?.q)?.label, formula && pc && !pc.inTotal ? 'utanför totalen' : null].filter(Boolean).join(' · ')
  const facts: [string, string | undefined][] = [
    ['Ingår', p.ingar],
    ['Notering', p.note],
    ['Grund', p.basis],
    ['Mängden', p.estimate && `${p.estimate.basis} (${fmtNum(p.estimate.lo)}–${fmtNum(p.estimate.hi)} ${p.unit})`],
  ]
  const refs = distinct([...(p.qtyRefs ?? []), ...p.refs])
  const names = chipNames(refs, (r) => refLabel(r, (d) => doc(d)?.short ?? d))
  return (
    <div data-testid={`krav-line-${p.nr}`} style={{ padding: '10px 0', borderBottom: '1px solid var(--row)' }}>
      <div style={{ display: 'flex', gap: 10, alignItems: 'baseline' }}>
        <span className="num" style={{ ...quiet, flex: 'none' }}>{p.nr}</span>
        <span style={{ fontSize: 14, fontWeight: 500, lineHeight: 1.45 }}>{p.name}</span>
      </div>
      <div className="num" style={{ ...quiet, marginTop: 3 }}>{qty || 'Mängd saknas'}</div>
      <div style={{ display: 'grid', gridTemplateColumns: '72px minmax(0,1fr)', gap: '5px 12px', marginTop: 8, fontSize: 13, lineHeight: 1.5 }}>
        {facts.filter(([, v]) => v).map(([label, v]) => <Fact key={label} label={label}>{v}</Fact>)}
        <Fact label="Källa">
          {refs.length ? refs.map((r, i) => <RefLink key={i} r={r} label={names.get(refKey(r))} onClick={() => openRef(r)} />) : <span style={quiet}>{noSourceText(p) ?? 'Ingen sida kopplad'}</span>}
        </Fact>
      </div>
    </div>
  )
}

const Fact = ({ label, children }: { label: string; children: React.ReactNode }) => (
  <><span style={quiet}>{label}</span><span style={{ minWidth: 0, overflowWrap: 'anywhere' }}>{children}</span></>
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
      <span style={quiet}>{needsLine(k) ? 'Stämmer: posterna tar allt som raden kräver.' : 'Stämmer: raden är omhändertagen.'}</span>
    </div>
  )
}
