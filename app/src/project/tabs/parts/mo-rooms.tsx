// Owner: U2. Moment "Per rum" (Main.dc.html tabKalk roomOn 600–618): hours per room type, from the bundle's
// room table ('rum'), each row expanding to the posts it is counted on. The rest is one line, then Totalt.
import { useState } from 'react'
import { useProject } from '../../context'
import type { Table } from '../../../types/bundle'
import { fmtH, fmtT, plural } from '../../../lib/format'
import { LevelChip } from '../../../ui/LevelChip'
import { fmtH1, fmtQ } from './ov-shared'
import { UNKNOWN, leftOutNote, unknownQty } from '../../../lib/truth'

const G = '24px minmax(0,1fr) 90px 120px 120px'
const GL = '44px minmax(0,1fr) 90px 100px 110px 120px'

export const roomTable = (tables: Table[]) => tables.find((t) => t.id === 'rum' && t.rows.some((r) => r.posts?.length))

export function MoRooms({ t }: { t: Table }) {
  const { b, calc, sel, select } = useProject()
  const [open, setOpen] = useState<Set<string>>(new Set())
  const byNr = new Map(b.posts.map((p) => [p.nr, p]))
  const rooms = t.rows.map((r) => {
    const n = Number(r.cells.n) || 0
    const ps = (r.posts ?? []).map((nr) => byNr.get(nr)).filter((p) => p && !p.outside && calc.posts[p.nr])
    const h = ps.reduce((a, p) => a + calc.posts[p!.nr].h, 0)
    return { id: r.id, label: String(r.cells.what), src: String(r.cells.src ?? ''), n, ps: ps as NonNullable<(typeof ps)[number]>[], h }
  }).filter((r) => r.ps.length)
  const used = new Set(rooms.flatMap((r) => r.ps.map((p) => p.nr)))
  const restPs = b.posts.filter((p) => !p.outside && !used.has(p.nr) && calc.posts[p.nr]?.inTotal)
  const restH = calc.total - rooms.reduce((a, r) => a + r.h, 0)
  const restSecs = [...new Set(restPs.map((p) => p.sec))]
  const leftOut = leftOutNote(b, calc)
  const toggle = (id: string) => setOpen((o) => { const s = new Set(o); if (s.has(id)) s.delete(id); else s.add(id); return s })

  return (
    <div className="card" data-testid="mo-rooms" style={{ overflow: 'hidden' }}><div style={{ overflowX: 'auto' }}><div style={{ minWidth: 640 }}>
      <div style={{ display: 'grid', gridTemplateColumns: G, gap: 12, padding: '10px 16px', fontSize: 12, color: 'var(--ink-2)', borderBottom: '1px solid var(--head)' }}>
        <span /><span>Rum</span><span style={{ textAlign: 'right' }}>Antal</span><span style={{ textAlign: 'right' }}>Tid per rum</span><span style={{ textAlign: 'right' }}>Timmar</span>
      </div>
      {rooms.map((r) => {
        const isOpen = open.has(r.id)
        const names = r.ps.map((p) => p.name)
        return (
          <div key={r.id}>
            <button className="b hov" aria-expanded={isOpen} onClick={() => toggle(r.id)}
              style={{ display: 'grid', gridTemplateColumns: G, gap: 12, alignItems: 'center', width: '100%', padding: '13px 16px', borderBottom: '1px solid var(--row)', textAlign: 'left', background: 'var(--sechead)' }}>
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#5F5E6B" strokeWidth="2" aria-hidden style={{ transition: 'transform .15s', transform: `rotate(${isOpen ? 90 : 0}deg)` }}><path d="M9 6l6 6-6 6" /></svg>
              <span style={{ minWidth: 0 }}>
                <span style={{ display: 'block', fontSize: 14, fontWeight: 500 }}>{r.label}</span>
                <span className="ell" style={{ display: 'block', fontSize: 12, color: 'var(--ink-2)', marginTop: 2 }}>{r.ps.length > 1 ? `${plural(r.ps.length, 'moment', 'moment')} · ${names.slice(0, 3).join(', ')}` : names[0] === r.label ? r.src : names[0]}</span>
              </span>
              <span className="num" style={{ textAlign: 'right', fontSize: 14 }}>{fmtQ(r.n)}</span>
              <span className="num" style={{ textAlign: 'right', fontSize: 14 }}>{r.n ? `${fmtT(r.h / r.n)} h` : '–'}</span>
              <span className="num" style={{ textAlign: 'right', fontSize: 14, fontWeight: 500 }}>{fmtH(r.h)} h</span>
            </button>
            {isOpen && (
              <div style={{ padding: '4px 16px 14px 52px', borderBottom: '1px solid var(--head)' }}>
                <div style={{ display: 'grid', gridTemplateColumns: GL, gap: 12, padding: '8px 0', fontSize: 12, color: 'var(--ink-2)', borderBottom: '1px solid var(--row)' }}>
                  <span>Nr</span><span>Ingår per rum</span><span style={{ textAlign: 'right' }}>Antal</span><span style={{ textAlign: 'right' }}>Tid per st</span><span style={{ textAlign: 'right' }}>Tid per rum</span><span>Säkerhet</span>
                </div>
                {r.ps.map((p) => {
                  const c = calc.posts[p.nr]
                  return (
                    <button key={p.nr} className="b hov" onClick={() => select('p:' + p.nr)} aria-current={sel === 'p:' + p.nr ? 'true' : undefined}
                      style={{ display: 'grid', gridTemplateColumns: GL, gap: 12, alignItems: 'center', width: '100%', padding: '8px 0', borderBottom: '1px solid var(--row)', textAlign: 'left', fontSize: 13, background: sel === 'p:' + p.nr ? 'var(--soft)' : undefined }}>
                      <span className="num" style={{ color: 'var(--ink-2)' }}>{p.nr}</span>
                      <span className="ell">{p.name}</span>
                      <span className="num" style={{ textAlign: 'right' }}>{unknownQty(c) ? UNKNOWN : c.q == null ? '–' : `${fmtQ(c.q)} ${p.unit}`}</span>
                      <span className="num" style={{ textAlign: 'right' }}>{fmtT(c.t)} h</span>
                      <span className="num" style={{ textAlign: 'right' }}>{r.n ? `${fmtT(c.h / r.n)} h` : '–'}</span>
                      <span><LevelChip lvl={c.lvl} q={c.q} /></span>
                    </button>
                  )
                })}
                <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', gap: '6px 16px', paddingTop: 10, fontSize: 12.5 }}>
                  <span className="num" style={{ fontWeight: 500 }}>{fmtQ(r.n)} × {r.n ? fmtT(r.h / r.n) : 0} h = {fmtH1(r.h)} h</span>
                  <span style={{ color: 'var(--ink-2)' }}>{r.src}</span>
                </div>
              </div>
            )}
          </div>
        )
      })}
      <div style={{ display: 'grid', gridTemplateColumns: '24px minmax(0,1fr) 120px', gap: 12, alignItems: 'center', padding: '13px 16px', borderBottom: '1px solid var(--row)' }}>
        <span />
        <span style={{ minWidth: 0 }}>
          <span style={{ display: 'block', fontSize: 14 }}>Övriga moment</span>
          <span style={{ display: 'block', fontSize: 12, color: 'var(--ink-2)', marginTop: 2 }}>{plural(restPs.length, 'moment', 'moment')} i avsnitt {restSecs.join(', ')} räknas inte per rum</span>
        </span>
        <span className="num" style={{ textAlign: 'right', fontSize: 14, fontWeight: 500 }}>{fmtH(restH)} h</span>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: '24px minmax(0,1fr) 120px', gap: 12, alignItems: 'center', padding: '14px 16px', fontSize: 14, fontWeight: 500 }}>
        <span /><span>Totalt{leftOut && <span className="num" style={{ display: 'block', fontSize: 12.5, fontWeight: 400, color: 'var(--ink-2)', marginTop: 2 }}>{leftOut}</span>}</span><span className="num" style={{ textAlign: 'right' }}>{fmtH(calc.total)} h</span>
      </div>
    </div></div></div>
  )
}
