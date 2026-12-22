// Owner: U4. Mängdunderlag (reference design tabM 916–983): symbol counts per sheet, room types, sortable tables.
import { useProject } from '../context'
import { MAIN } from './parts/an-ui'
import { MaSymbols } from './parts/ma-sym'
import { MaTable } from './parts/ma-table'
import { MaTypes, typeCounts } from './parts/ma-types'
import { MaQty, MaRecon, countFlags } from './parts/ma-qty'
import { roomTable } from './parts/mo-rooms'

export default function Mangder() {
  const { b, sym, review } = useProject()
  const hasSym = Object.values(sym).some((f) => f.boxes.length > 0)
  // A table that only lists symbol counts of a sheet whose sym file is loaded is shown live by MaSymbols instead.
  const symDoc = (t: (typeof b.tables)[number]) => {
    const ds = new Set(t.rows.flatMap((r) => (r.refs ?? []).filter((x) => x.sym).map((x) => x.d)))
    return ds.size === 1 && t.rows.every((r) => r.refs?.some((x) => x.sym)) ? [...ds][0] : null
  }
  // the room table is shown as "Mängder", with the count conflicts under it
  const rum = roomTable(b.tables)
  const recon = rum ? countFlags(b.flags) : []
  // a private reading leaves out the pipeline's register of measures without a post (closing.py), which the reference
  // design does not have and whose column only says to check them
  const tables = b.tables.filter((t) => t !== rum && !(review && t.id.startsWith('observations')))
    .filter((t) => { const d = symDoc(t); return !(d && sym[d]?.boxes.length) })
  const empty = !hasSym && tables.length === 0 && !rum
  return (
    <div style={MAIN}>
      <MaSymbols />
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
