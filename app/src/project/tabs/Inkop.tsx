/** Inköpslista: one row per product of the result, each the article the electrician buys, with the posts that take it,
 * its count and its make. The rows, counts and makes are the reading's; a code is shown only where a quote of the
 * product prints it. The E-nummer goes to Excel only. */
import type { Product, Ref } from '../../types/bundle'
import { chipNames, distinct, quoted, refKey, refLabel } from '../../lib/refs'
import { plural } from '../../lib/format'
import { noSourceText, optionOnly, origin } from '../../lib/truth'
import { StatusGlyph } from '../../ui/StatusGlyph'
import { useProject } from '../context'
import { CardHead, MAIN, RefLink, SEL_BG, rowKeys } from './parts/an-ui'
import { fmtQ, useGoTab } from './parts/ov-shared'

const GRID = { display: 'grid', gridTemplateColumns: '96px minmax(220px,1.6fr) 110px 52px minmax(150px,1fr)', gap: 14, alignItems: 'start' } as const
const QUIET = { fontSize: 12.5, color: 'var(--ink-2)' } as const
const LINK = { fontSize: 13.5, color: 'var(--ink)', textDecoration: 'underline', textDecorationColor: 'rgba(23,22,43,.28)', textUnderlineOffset: 3, padding: '0 2px' } as const

function Row({ p }: { p: Product }) {
  const { b, sel, select, doc } = useProject()
  const goTab = useGoTab()
  const id = `prod:${p.id}`
  const open = (r?: Ref) => select(id, r)
  const names = chipNames(p.refs, (r) => refLabel(r, (d) => doc(d)?.short ?? d))
  const missing = p.q == null || p.lvl === 'SM'
  const none = noSourceText({ refs: p.refs })
  return (
    <div data-testid={`inkop-${p.id}`} {...rowKeys(() => open())} className="hov"
      style={{ ...GRID, padding: '12px 18px', borderTop: '1px solid var(--row)', fontSize: 13.5, cursor: 'pointer', ...(sel === id ? SEL_BG : null) }}>
      <span data-testid="inkop-nr" style={{ display: 'flex', flexWrap: 'wrap', gap: '2px 4px' }}>
        {p.posts.map((nr) => <button key={nr} type="button" className="b num" onClick={(e) => { e.stopPropagation(); goTab('moment', 'p:' + nr) }} style={LINK}>{nr}</button>)}
      </span>
      <span style={{ minWidth: 0 }}>
        <span style={{ display: 'block', color: 'var(--ink)', lineHeight: 1.4 }}>{p.name}</span>
        {quoted(p.code, p.refs) && <span style={{ display: 'block', ...QUIET, marginTop: 2 }}>{p.code}</span>}
        {optionOnly(p, b.posts) && <span style={{ display: 'block', ...QUIET, marginTop: 2 }}>Option, utanför totalen</span>}
      </span>
      <span style={{ textAlign: 'right' }}>
        <span className="num" data-testid="inkop-q" style={{ display: 'block', color: 'var(--ink)' }}>{missing ? '–' : fmtQ(p.q!)}</span>
        {(missing || p.lvl === 'A') && <span style={{ display: 'block', ...QUIET, marginTop: 2 }}>{missing ? 'Mängd saknas' : origin('A')?.label ?? 'Inte i underlaget'}</span>}
      </span>
      <span style={{ color: 'var(--ink-2)' }}>{p.unit}</span>
      <span style={{ minWidth: 0 }}>
        {p.maker ? <span style={{ display: 'block', color: 'var(--ink)', lineHeight: 1.4 }}>{p.maker}</span>
          : <span style={{ display: 'flex', alignItems: 'center', gap: 7, ...QUIET }}><StatusGlyph kind="half" />Fabrikat anges inte</span>}
        <span data-testid="inkop-src" style={{ display: 'flex', flexWrap: 'wrap', gap: '2px 6px' }}>
          {none ? <span style={QUIET}>{none}</span> : distinct(p.refs).map((r) => <RefLink key={refKey(r)} r={r} label={names.get(refKey(r))} stop onClick={() => open(r)} />)}
        </span>
      </span>
    </div>
  )
}

export default function Inkop() {
  const { b } = useProject()
  const ps = b.products
  return (
    <div style={MAIN}>
      <section className="card" data-testid="inkop-list" aria-label="Inköpslista" style={{ overflow: 'hidden' }}>
        <CardHead title="Vad behöver köpas in" count={ps.length ? plural(ps.length, 'produkt', 'produkter') : undefined} />
        {!ps.length && <div style={{ padding: '0 18px 12px', marginTop: -4, fontSize: 13.5, color: 'var(--ink-2)' }}>Läsningen tog inte fram några produkter.</div>}
        {ps.length > 0 && (
          <div style={{ overflowX: 'auto' }}><div style={{ minWidth: 640 }}>
            <div style={{ ...GRID, padding: '8px 18px', ...QUIET, borderTop: '1px solid var(--row)' }}>
              <span>Nr</span><span>Produkt</span><span style={{ textAlign: 'right' }}>Mängd</span><span>Enhet</span><span>Fabrikat</span>
            </div>
            {ps.map((p) => <Row key={p.id} p={p} />)}
          </div></div>
        )}
      </section>
    </div>
  )
}
