// Owner: U4. Mängdunderlag (reference design tabM 916–983): room types, sortable tables.
import { useProject } from '../context'
import { MAIN } from './parts/an-ui'
import { MaTable } from './parts/ma-table'
import { MaTypes, typeCounts } from './parts/ma-types'
import { MaQty, MaRecon, countFlags } from './parts/ma-qty'
import { MaDrawn } from './parts/ma-drawn'
import { roomTable } from './parts/mo-rooms'
import { DRAWN } from '../../lib/drawn'

export default function Mangder() {
  const { b, review } = useProject()
  // the room table is shown as "Mängder", with the count conflicts under it
  const rum = roomTable(b.tables)
  const recon = rum ? countFlags(b.flags) : []
  // a private reading leaves out the pipeline's register of measures without a post (closing.py), which the reference
  // design does not have and whose column only says to check them. MaDrawn shows the drawings' counts
  const tables = b.tables.filter((t) => t !== rum && t.id !== DRAWN && !(review && t.id.startsWith('observations')))
  const empty = tables.length === 0 && !rum && !b.tables.some((t) => t.id === DRAWN)
  return (
    <div style={MAIN}>
      <MaDrawn />
      {rum && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16, marginBottom: 16 }}>
          <MaQty t={rum} />
          {recon.length > 0 && <MaRecon flags={recon} />}
        </div>
      )}
      {tables.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          {tables.map((t) => {
            const types = typeCounts(t)
            return [
              types.length > 1 && <MaTypes key={`${t.id}-types`} counts={types} />,
              <MaTable key={t.id} t={t} maxRows={t.rows.length > 40 ? 30 : undefined} />,
            ]
          })}
        </div>
      )}
      {empty && <div className="card" style={{ padding: '28px 22px', fontSize: 14, color: 'var(--ink-2)' }}>Inga mängder</div>}
    </div>
  )
}
