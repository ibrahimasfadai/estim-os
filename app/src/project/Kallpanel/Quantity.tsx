/** A post's quantity in the Källpanel (reference design §19, shots 066 and 069). */
import type { CSSProperties } from 'react'
import type { Post } from '../../types/bundle'
import { useProject } from '../context'
import { takes } from '../review'
import { useMe } from '../../app/me'
import { unknownQty } from '../../lib/truth'
import { fmtQ } from '../tabs/parts/ov-shared'
import { NumInput } from '../tabs/parts/mo-input'

/**
 * "Mängd" with a field that saves on Enter or blur and reverts on Escape, for whoever may change it, and the figure
 * alone for anyone else. Then what the post includes, and "Ändrad av dig" with Återställ after the person's own change.
 */
export function Quantity({ p }: { p: Post }) {
  const { calc, review, edits, correct } = useProject()
  const me = useMe((s) => s.me?.email)
  const c = calc.posts[p.nr]
  if (!c) return null
  const rp = review.posts.find((x) => x.nr === p.nr)
  const original = rp?.original
  // The server takes a new quantity for a post that counts and is not a share (api/review.py, decide).
  const typed = edits && p.unit !== '%' && !!rp?.included
  // Its last correction of the post says who changed it; a change is "av dig" only when it is the person's own.
  const mine = review.history.findLast((e) => e.nr === p.nr)?.who === me
  const undo = edits && rp && takes(rp, original) ? () => correct(p.nr, original) : null
  const counted = !p.pctOf && p.lvl !== 'EXT'
  const changed = c.overridden && mine
  if (!counted && !p.ingar && !changed) return null
  const missing = c.q == null || c.lvl === 'SM'
  const figure = unknownQty(c) || c.q == null ? '–' : (c.lvl === 'SM' ? '≈ ' : '') + fmtQ(c.q)
  return (
    <div style={{ marginTop: 14, borderTop: '1px solid var(--row)', paddingTop: 12, fontSize: 13 }}>
      {counted && (
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10 }}>
          <span style={{ fontWeight: 500 }}>Mängd</span>
          <span style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            {typed
              ? <NumInput value={c.q} format={fmtQ} width={100} testId={`qty-${p.nr}`} label={`Mängd för ${p.nr}`} placeholder={missing ? 'Saknas' : 'Fyll i'} missing={missing}
                  onCommit={(v) => correct(p.nr, v)} style={{ height: 34 }} />
              : <span className="num" data-testid={`qty-${p.nr}`} style={{ fontSize: 13.5 }}>{figure}</span>}
            <span style={unit}>{p.unit}</span>
          </span>
        </div>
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

const unit: CSSProperties = { fontSize: 12, fontWeight: 500, color: 'var(--ink-2)', background: 'var(--chip)', boxShadow: 'inset 0 0 0 1px #E8E8EC', borderRadius: 6, padding: '3px 8px' }
