// Owner: U4. Mängdunderlag (reference design tabM 916–983): symbol counts per sheet, room types, sortable tables.
import { useProject } from '../context'
import { MAIN } from './parts/an-ui'
import { MaRooms } from './parts/ma-rooms'
import { MaSymbols } from './parts/ma-sym'
import { MaTable } from './parts/ma-table'

export default function Mangder() {
  const { b, sym } = useProject()
  const note = b.copy.mangdNote
  const showNote = note && !b.tables.some((t) => t.note === note)
  const hasSym = Object.values(sym).some((f) => f.boxes.length > 0)
  // A table that only lists symbol counts of a sheet whose sym file is loaded is shown live by MaSymbols instead.
  const symDoc = (t: (typeof b.tables)[number]) => {
    const ds = new Set(t.rows.flatMap((r) => (r.refs ?? []).filter((x) => x.sym).map((x) => x.d)))
    return ds.size === 1 && t.rows.every((r) => r.refs?.some((x) => x.sym)) ? [...ds][0] : null
  }
  const tables = b.tables.filter((t) => { const d = symDoc(t); return !(d && sym[d]?.boxes.length) })
  const empty = !hasSym && tables.length === 0
  return (
    <div style={MAIN}>
      {showNote && (
        <div style={{ margin: '0 2px 16px', display: 'flex', gap: 9, alignItems: 'baseline', fontSize: 14.5, color: 'var(--ink)', lineHeight: 1.5 }}>
          <span aria-hidden style={{ display: 'inline-block', width: 9, height: 9, flex: 'none', borderRadius: '50%', boxShadow: 'inset 0 0 0 1.5px #B89A70', background: 'linear-gradient(90deg,#B89A70 50%,transparent 50%)' }} />
          <span>{note}</span>
        </div>
      )}
      <MaSymbols />
      <MaRooms />
      {tables.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          {tables.map((t) => <MaTable key={t.id} t={t} maxRows={t.rows.length > 40 ? 30 : undefined} />)}
        </div>
      )}
      {empty && <div className="card" style={{ padding: '28px 22px', fontSize: 14, color: 'var(--ink-2)' }}>Mängderna står i kalkylens poster.</div>}
    </div>
  )
}
