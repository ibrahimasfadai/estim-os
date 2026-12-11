/** "Lägenhetstyper" (reference design mTypes): count per room count, as small bars, from a table's Typ column. */
import type { Table } from '../../../types/bundle'
import { fmtNum } from '../../../lib/format'
import { CardHead } from './an-ui'

/** "3,5 rum och kök" → 3.5; null when the cell does not start with a room count. */
const rooms = (v: unknown) => { const m = /^(\d+(?:[,.]5)?)\s*rum/.exec(String(v ?? '')); return m ? Number(m[1].replace(',', '.')) : null }

export const typeCounts = (t: Table) => {
  if (!t.cols.some((c) => c.k === 'typ')) return []
  const n = new Map<number, number>()
  for (const r of t.rows) { const k = rooms(r.cells.typ); if (k != null) n.set(k, (n.get(k) ?? 0) + 1) }
  return [...n].sort((a, b) => a[0] - b[0])
}

export function MaTypes({ counts }: { counts: [number, number][] }) {
  const max = Math.max(...counts.map(([, n]) => n))
  return (
    <section className="card" data-testid="ma-types" style={{ overflow: 'hidden' }}>
      <CardHead title="Lägenhetstyper" />
      <div style={{ display: 'flex', gap: 18, alignItems: 'flex-end', flexWrap: 'wrap', padding: '4px 18px 18px' }}>
        {counts.map(([r, n]) => (
          <div key={r} style={{ width: 52, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 6 }}>
            <span className="num" style={{ fontSize: 13, color: 'var(--ink)' }}>{fmtNum(n)}</span>
            <span style={{ display: 'flex', alignItems: 'flex-end', width: 22, height: 44 }}>
              <span style={{ display: 'block', width: '100%', borderRadius: '4px 4px 0 0', background: 'rgba(23,22,43,.55)', height: Math.max(3, Math.round((n / max) * 44)) }} />
            </span>
            <span className="num" style={{ fontSize: 13, color: 'var(--ink-2)', whiteSpace: 'nowrap' }}>{fmtNum(r, Number.isInteger(r) ? 0 : 1)} rok</span>
          </div>
        ))}
      </div>
    </section>
  )
}
