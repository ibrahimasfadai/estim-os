/** Room-type tiles (Ekorren): posts priced per Sektionsdata typrum (norm codes 4.xxx), counts from the calc. */
import { fmtH, fmtNum, fmtT } from '../../../lib/format'
import { useProject } from '../../context'
import { LevelChip } from '../../../ui/LevelChip'
import { SEL_BG } from './an-ui'

export function MaRooms() {
  const { b, calc, sel, select } = useProject()
  const { posts: cp } = calc
  const rooms = b.posts.filter((p) => p.norm && /^4\.\d{3}$/.test(p.norm.code) && !p.outside && (cp[p.nr]?.q ?? 0) > 0)
  if (rooms.length < 2) return null
  const totalRooms = rooms.reduce((a, p) => a + (calc.posts[p.nr]?.q ?? 0), 0)
  return (
    <div style={{ marginBottom: 22 }}>
      <div style={{ display: 'flex', alignItems: 'baseline', gap: 12, margin: '0 2px 12px', flexWrap: 'wrap' }}>
        <h2 style={{ margin: 0, fontSize: 22, fontWeight: 300, letterSpacing: '-0.01em' }}>Rum per <span style={{ fontWeight: 500 }}>typrum</span></h2>
        <span className="num" style={{ fontSize: 14, color: 'var(--ink-2)' }}>{fmtNum(totalRooms)} rum ur lägenhetsförteckningen och planerna</span>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(176px, 1fr))', gap: 12 }}>
        {rooms.map((p) => {
          const c = calc.posts[p.nr]
          const on = sel === 'p:' + p.nr
          return (
            <button key={p.nr} type="button" className="b card hov" data-testid={`ma-room-${p.nr}`} onClick={() => select('p:' + p.nr)}
              style={{ padding: '15px 17px 14px', display: 'flex', flexDirection: 'column', gap: 4, ...(on ? SEL_BG : null) }}>
              <span style={{ fontSize: 13.5, color: 'var(--ink-2)' }}>{p.norm!.label}</span>
              <span className="num" style={{ fontSize: 30, fontWeight: 200, letterSpacing: '-0.03em', lineHeight: 1.1 }}>{fmtNum(c?.q ?? 0)}</span>
              <span className="num" style={{ fontSize: 13, color: 'var(--ink-2)' }}>× {fmtT(c?.t ?? p.t)} h = {fmtH(c?.h ?? 0)} h</span>
              <span className="num" style={{ fontSize: 12.5, color: 'var(--ink)', marginTop: 4 }}>Sektionsdata El · {p.norm!.code}</span>
              <span style={{ marginTop: 2 }}><LevelChip lvl={c?.lvl ?? p.lvl} /></span>
            </button>
          )
        })}
      </div>
    </div>
  )
}
