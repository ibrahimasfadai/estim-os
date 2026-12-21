/** Mängdunderlag "Mängder" and "Avstämning" (Main.dc.html tabM 957–995): the counts the calc rests on, what each
 *  one drives in hours, and the count conflicts found between the documents. Built from the bundle's room table. */
import { useProject } from '../../context'
import type { Flag, Table } from '../../../types/bundle'
import { fmtH, fmtT } from '../../../lib/format'
import { refLabel } from '../../../lib/refs'
import { CardHead, SEL_BG, rowKeys } from './an-ui'
import { fmtQ, useGoTab } from './ov-shared'
import { useOpenRow } from './ma-table'

const G = 'minmax(150px,1.2fr) 56px minmax(170px,1.4fr) minmax(130px,1.1fr) 90px'
const SEG = { R: '#5E8A70', A: '#D6BFA0' }

export function MaQty({ t }: { t: Table }) {
  const { calc, sel } = useProject()
  const openRow = useOpenRow()
  const go = useGoTab()
  const rows = t.rows.map((r) => {
    const ps = (r.posts ?? []).filter((nr) => calc.posts[nr])
    const h = ps.reduce((a, nr) => a + calc.posts[nr].h, 0)
    return { r, n: Number(r.cells.n) || 0, ps, h }
  })
  const posts = (n: number) => `${n} ${n === 1 ? 'post' : 'poster'}`
  return (
    <section className="card" data-testid="ma-qty" style={{ overflow: 'hidden' }}>
      <CardHead title="Mängder" count={`${rows.length} mängder`} />
      <div style={{ overflowX: 'auto' }}><div style={{ minWidth: 640 }}>
        <div style={{ display: 'grid', gridTemplateColumns: G, gap: 12, padding: '8px 18px', fontSize: 12, color: 'var(--ink-2)', borderTop: '1px solid var(--head)', borderBottom: '1px solid var(--head)' }}>
          <span>Mängd</span><span style={{ textAlign: 'right' }}>Antal</span><span>Underlag</span><span>Påverkar</span><span style={{ textAlign: 'right' }}>Per styck</span>
        </div>
        {rows.map(({ r, n, ps, h }) => {
          const key = `row:${t.id}:${r.id}`
          return (
            <div key={r.id} data-testid={`ma-row-${t.id}-${r.id}`} {...rowKeys(() => openRow(key, ps))} className="hov"
              style={{ display: 'grid', gridTemplateColumns: G, gap: 12, alignItems: 'start', padding: '11px 18px', borderBottom: '1px solid var(--row)', fontSize: 13.5, cursor: 'pointer', ...(sel === key ? SEL_BG : null) }}>
              <span style={{ lineHeight: 1.4 }}>{String(r.cells.what)}</span>
              <span className="num" style={{ textAlign: 'right', lineHeight: 1.4 }}>{fmtQ(n)}</span>
              <span style={{ display: 'flex', flexDirection: 'column', gap: 6, minWidth: 0 }}>
                <span className="num" style={{ lineHeight: 1.4 }}>{String(r.cells.src ?? '')}</span>
                <span style={{ display: 'flex', width: 72, height: 6, borderRadius: 999, overflow: 'hidden', background: 'rgba(0,0,0,.05)' }}>
                  <span style={{ flex: 1, background: r.lvl === 'A' ? SEG.A : SEG.R }} />
                </span>
              </span>
              {ps.length ? (
                <button className="b num" onClick={(e) => { e.stopPropagation(); go('moment', 'p:' + ps[0]) }}
                  style={{ textAlign: 'left', lineHeight: 1.4, textDecoration: 'underline', textDecorationColor: 'rgba(0,0,0,.2)', textUnderlineOffset: 3, alignSelf: 'start' }}>
                  {posts(ps.length)} · {fmtH(h)} h
                </button>
              ) : <span />}
              <span className="num" style={{ textAlign: 'right', lineHeight: 1.4 }}>{n ? `≈ ${fmtT(h / n)} h` : '–'}</span>
            </div>
          )
        })}
      </div></div>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px 16px', fontSize: 12.5, color: 'var(--ink-2)', padding: '10px 18px' }}>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 7 }}><span style={{ width: 8, height: 8, borderRadius: '50%', background: SEG.R }} />Räknat ur ritning eller lista</span>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 7 }}><span style={{ width: 8, height: 8, borderRadius: '50%', background: SEG.A }} />Antaget</span>
      </div>
    </section>
  )
}

/** Count conflicts: flags that point at rows of a list (lägenhetsförteckning and the like). */
export const countFlags = (flags: Flag[]) => flags.filter((f) => f.kind === 'motstrid' && f.refs.some((r) => r.rows?.length))

export function MaRecon({ flags }: { flags: Flag[] }) {
  const { doc, select, openRef } = useProject()
  const short = (d: string) => doc(d)?.short ?? d
  return (
    <section className="card" data-testid="ma-recon" style={{ overflow: 'hidden' }}>
      <CardHead title="Avstämning" />
      <div style={{ padding: '0 18px 4px' }}>
        {flags.map((f) => {
          const r = f.refs[f.refs.length - 1]
          return (
            <div key={f.id} style={{ display: 'flex', gap: 10, alignItems: 'baseline', justifyContent: 'space-between', padding: '11px 0', borderTop: '1px solid var(--row)', fontSize: 13.5 }}>
              <button className="b" onClick={() => select('f:' + f.id)} style={{ display: 'flex', gap: 9, alignItems: 'baseline', minWidth: 0, textAlign: 'left' }}>
                <span aria-hidden style={{ display: 'inline-block', width: 9, height: 9, flex: 'none', borderRadius: '50%', boxShadow: 'inset 0 0 0 1.5px #B89A70', background: 'linear-gradient(90deg,#B89A70 50%,transparent 50%)' }} />
                <span className="num" style={{ lineHeight: 1.5 }}>{f.desc}</span>
              </button>
              {r && <button className="b" onClick={() => openRef(r)} style={{ flex: 'none', fontSize: 13, color: 'var(--ink-2)', textDecoration: 'underline', textDecorationColor: 'rgba(23,22,43,.25)', textUnderlineOffset: 3 }}>{refLabel(r, short)}</button>}
            </div>
          )
        })}
      </div>
    </section>
  )
}
