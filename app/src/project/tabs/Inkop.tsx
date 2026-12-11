/** Inköpslista: one row per product of the result, each the article the electrician buys, with its E-nummer, count
 * and sources. The rows, counts and E-nummer are the reading's; an E-nummer is shown only where a checked quote prints
 * it (pipeline/check.py), and a code only where a quote of the product prints it. */
import type { Product, Ref } from '../../types/bundle'
import { chipNames, distinct, quoted, refKey, refLabel } from '../../lib/refs'
import { fmtNum, plural } from '../../lib/format'
import { UNKNOWN, noSourceText, optionOnly, origin } from '../../lib/truth'
import { useStore } from '../../state/store'
import { useProject } from '../context'
import { CardHead, MAIN, RefLink, SEL_BG, rowKeys } from './parts/an-ui'
import { fmtQ } from './parts/ov-shared'

const GRID = { display: 'grid', gridTemplateColumns: '96px minmax(220px,1.6fr) 110px 52px minmax(150px,1fr)', gap: 14, alignItems: 'start' } as const
const QUIET = { fontSize: 12.5, color: 'var(--ink-2)' } as const

function Row({ p }: { p: Product }) {
  const { b, sel, select, doc } = useProject()
  const setUi = useStore((s) => s.setUi)
  const id = `prod:${p.id}`
  const open = (r?: Ref) => { select(id, r); if (useStore.getState().ui.panel === 'closed') setUi({ panel: 'open' }) }
  const names = chipNames(p.refs, (r) => refLabel(r, (d) => doc(d)?.short ?? d))
  const from = origin(p.lvl, p.q)
  // the hint for an unknown count speaks of a post's total, and a product has none
  const unknown = p.q == null || p.lvl === 'SM'
  const none = noSourceText({ refs: p.refs })
  return (
    <div data-testid={`inkop-${p.id}`} {...rowKeys(() => open())} className="hov"
      style={{ ...GRID, padding: '12px 18px', borderTop: '1px solid var(--row)', fontSize: 13.5, cursor: 'pointer', ...(sel === id ? SEL_BG : null) }}>
      <span className="num" data-testid="inkop-enr" style={{ color: p.enr ? 'var(--ink)' : 'var(--ink-2)' }}>{p.enr ?? '–'}</span>
      <span style={{ minWidth: 0 }}>
        <span style={{ display: 'block', color: 'var(--ink)', lineHeight: 1.4 }}>{p.name}</span>
        <span style={{ display: 'block', ...QUIET, marginTop: 2 }}>{[quoted(p.code, p.refs) && p.code, p.maker].filter(Boolean).join(' · ')}</span>
        {optionOnly(p, b.posts) && <span style={{ display: 'block', ...QUIET, marginTop: 2 }}>Option, utanför totalen</span>}
      </span>
      <span style={{ textAlign: 'right' }}>
        <span className="num" data-testid="inkop-q" style={{ display: 'block', color: 'var(--ink)' }}>{p.q == null || unknown ? UNKNOWN : fmtQ(p.q)}</span>
        {from && <span style={{ display: 'block', ...QUIET, marginTop: 2 }} title={unknown ? undefined : from.hint}>{from.label}</span>}
      </span>
      <span style={{ color: 'var(--ink-2)' }}>{p.unit}</span>
      <span style={{ display: 'flex', flexWrap: 'wrap', gap: '2px 6px', minWidth: 0 }}>
        {none ? <span style={QUIET}>{none}</span> : distinct(p.refs).map((r) => <RefLink key={refKey(r)} r={r} label={names.get(refKey(r))} stop onClick={() => open(r)} />)}
      </span>
    </div>
  )
}

export default function Inkop() {
  const { b } = useProject()
  const ps = b.products
  const withEnr = ps.filter((p) => p.enr).length
  return (
    <div style={MAIN}>
      <section className="card" data-testid="inkop-list" aria-label="Inköpslista" style={{ overflow: 'hidden' }}>
        <CardHead title="Vad behöver köpas in" count={ps.length ? `${plural(ps.length, 'produkt', 'produkter')}, ${fmtNum(withEnr)} med E-nummer` : undefined} />
        <div style={{ padding: '0 18px 12px', marginTop: -4, fontSize: 13.5, color: 'var(--ink-2)' }}>
          {ps.length ? 'Antal och E-nummer är läsningens. En ändrad post i Moment ändrar inte antalet här.' : 'Läsningen tog inte fram några produkter.'}
        </div>
        {ps.length > 0 && (
          <div style={{ overflowX: 'auto' }}><div style={{ minWidth: 640 }}>
            <div style={{ ...GRID, padding: '8px 18px', ...QUIET, borderTop: '1px solid var(--row)' }}>
              <span>E-nummer</span><span>Produkt</span><span style={{ textAlign: 'right' }}>Antal</span><span>Enhet</span><span>Källa</span>
            </div>
            {ps.map((p) => <Row key={p.id} p={p} />)}
          </div></div>
        )}
      </section>
    </div>
  )
}
