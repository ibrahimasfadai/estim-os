import { distinct, refKey, refLabel } from '../../lib/refs'
import type { Krav, Ref } from '../../types/bundle'

type Props = { rows: Krav[]; open: (ref: Ref) => void; short: (doc: string) => string }

/** Keep nearby cells distinct from the citations used for pricing and counting. */
export function TableContext({ rows, open, short }: Props) {
  const sources = distinct(rows.flatMap(({ rowContext: c, refs }) =>
    c?.q && refs.length && refs.every((r) => r.d === c.d && r.p === c.p && r.line && r.endLine
      && c.line && c.endLine && r.line >= c.line && r.endLine <= c.endLine) ? [c] : []))
  if (!sources.length) return null
  return (
    <details data-testid="table-context" open={sources.length === 1}
      style={{ borderTop: '1px solid var(--row)', marginTop: 12, paddingTop: 10, fontSize: 13, lineHeight: 1.45 }}>
      <summary style={{ cursor: 'pointer', fontWeight: 500 }}>Tabelltext vid kravet {sources.length > 1 && `(${sources.length} rader)`}</summary>
      <div style={{ color: 'var(--ink-2)', marginTop: 4 }}>Kontrollera antal och leveransansvar separat.</div>
      {sources.map((r) => (
        <button key={refKey(r)} className="b hov" type="button" onClick={() => open(r)} data-testid="table-source"
          style={{ display: 'block', width: '100%', padding: '7px 0', textAlign: 'left', overflowWrap: 'anywhere' }}>
          <span style={{ display: 'block' }}>{r.q}</span>
          <span className="num" style={{ color: 'var(--ink-2)', fontSize: 12.5 }}>{refLabel(r, short)} · rad {r.line}–{r.endLine} →</span>
        </button>
      ))}
    </details>
  )
}
