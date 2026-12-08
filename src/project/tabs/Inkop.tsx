// Owner: U2. Inköpslista (Main.dc.html tabMat 735–760, matGroups 2988–3004): what has to be bought, grouped,
// with quantities from the calc and the brand the documents name.
import { useMemo } from 'react'
import { Download } from 'lucide-react'
import { useProject } from '../context'
import type { Post, Ref } from '../../types/bundle'
import { refLabel } from '../../lib/refs'
import { toast } from '../../export/download'
import { MAIN, SEL_BG } from './parts/an-ui'
import { fmtQ } from './parts/ov-shared'

const MGRP: [string, string, RegExp][] = [
  ['cen', 'Centraler och apparater', /central|mätarplats|mätare/i],
  ['ut', 'Strömbrytare och uttag', /uttag|dimmer|strömställ|tryckknapp/i],
  ['bel', 'Belysning', /armatur|belysning|lampstickpropp|\bL\d\b/i],
  ['kab', 'Kabel', /huvudledning|servisledning|kabel|matning|ledningsinstallation|tomrör|ledning/i],
  ['ovr', 'Övrigt', /./],
]
/** Work without material of its own (the reference design leaves out posts with no material price; we have no prices). */
const LABOUR = /syn och protokoll|rivning|demonter|provning|protokoll|projekter|bygghandling|handlingar|beräkning|möte|samordning|anmälan|dimensionering|kvalitetsplan|egenkontroll|märkning|relations|drift- och|utbildning|servicebesök|besiktning|genomgång|etablering|inventering|adressering|programmering|frånkoppling|utsättning|avfall|underlag|funktionstest|isolationsmätning|anpassning|omkoppling|förlängning och flytt|håltagning|byggström|provisoris|tillfällig|flytt av|instruktioner|enlinjeschem|levereras av/i
const NO_MAT_UNITS = new Set(['%', 'h', 'post', 'ritn', 'gr', 'zon', 'etapp', 'trapphus'])

interface Brand { name: string; src?: Ref; eq?: Ref }

export default function Inkop() {
  const { b, calc, sel, select, openRef, doc } = useProject()
  const label = (r: Ref) => refLabel(r, (d) => doc(d)?.short ?? d)

  const groups = useMemo(() => {
    const brandOf = (p: Post): Brand | null => {
      const pr = b.products.find((x) => x.posts.includes(p.nr) && x.maker && x.refs.length)
      if (pr) return { name: pr.name, src: pr.refs[0], eq: b.brandEq }
      const br = b.brands?.find((x) => new RegExp(x.match, 'i').test(p.name))
      return br ? { name: br.name, src: br.ref, eq: br.eq } : null
    }
    const ps = b.posts.filter((p) => !p.outside && !p.pctOf && !NO_MAT_UNITS.has(p.unit) && !LABOUR.test(p.name) && calc.posts[p.nr]?.lvl !== 'SP' && calc.posts[p.nr]?.lvl !== 'EXT')
    return MGRP.map(([k, title]) => ({
      k, title,
      rows: ps.filter((p) => MGRP.find((g) => g[2].test(p.name))![0] === k).map((p) => ({ p, q: calc.posts[p.nr]?.q ?? null, lvl: calc.posts[p.nr]?.lvl, brand: brandOf(p) })),
    })).filter((g) => g.rows.length)
  }, [b, calc])
  const n = groups.reduce((a, g) => a + g.rows.length, 0)
  const grid = { display: 'grid', gridTemplateColumns: '44px minmax(200px,1.6fr) 90px 56px minmax(200px,1.3fr)', gap: 12, alignItems: 'start' } as const

  return (
    <div style={MAIN}>
      <section className="card" style={{ padding: '22px 24px', marginBottom: 16 }}>
        <h2 style={{ margin: 0, fontSize: 22, fontWeight: 300, letterSpacing: '-0.01em', color: 'var(--ink)' }}>Vad behöver <span style={{ fontWeight: 500 }}>köpas in</span></h2>
        <div className="num" style={{ fontSize: 13, color: 'var(--ink-2)', marginTop: 5 }}>{n} produkter i {groups.length} inköpsgrupper. Antal ur kalkylen, priser lägger ni på själva.</div>
      </section>
      {groups.map((g) => (
        <section key={g.k} className="card" data-testid={`inkop-${g.k}`} style={{ overflow: 'hidden', marginBottom: 16 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap', padding: '16px 18px 12px' }}>
            <div style={{ display: 'flex', alignItems: 'baseline', gap: 10 }}>
              <h2 style={{ margin: 0, fontSize: 15, fontWeight: 500, color: 'var(--ink)' }}>{g.title}</h2>
              <span className="num" style={{ fontSize: 13, color: 'var(--ink-2)' }}>{g.rows.length} {g.rows.length === 1 ? 'produkt' : 'produkter'}</span>
            </div>
            <button className="b" onClick={() => toast('Export för prisförfrågan kommer snart.')} style={{ display: 'inline-flex', alignItems: 'center', gap: 7, height: 32, padding: '0 12px', borderRadius: 999, fontSize: 13, fontWeight: 500, color: 'var(--ink)', background: '#fff', boxShadow: 'inset 0 0 0 1px rgba(0,0,0,.08)' }}>
              <Download size={14} strokeWidth={1.6} />Exportera för prisförfrågan
            </button>
          </div>
          <div style={{ overflowX: 'auto' }}><div style={{ minWidth: 680 }}>
            <div style={{ ...grid, padding: '8px 18px', fontSize: 12, color: 'var(--ink-2)', borderTop: '1px solid rgba(0,0,0,.06)', borderBottom: '1px solid rgba(0,0,0,.06)' }}>
              <span>Nr</span><span>Produkt</span><span style={{ textAlign: 'right' }}>Mängd</span><span>Enhet</span><span>Fabrikat</span>
            </div>
            {g.rows.map(({ p, q, lvl, brand }) => (
              <div key={p.nr} style={{ ...grid, padding: '11px 18px', borderBottom: '1px solid rgba(0,0,0,.05)', fontSize: 13.5, ...(sel === 'p:' + p.nr ? SEL_BG : null) }}>
                <button className="b num" onClick={() => select('p:' + p.nr)} style={{ fontSize: 13, color: 'var(--ink-2)', textAlign: 'left', textDecoration: 'underline', textDecorationColor: 'rgba(0,0,0,.2)', textUnderlineOffset: 3 }}>{p.nr}</button>
                <span style={{ color: 'var(--ink)', lineHeight: 1.4 }}>{p.name}</span>
                <span style={{ textAlign: 'right' }}>
                  <span className="num" style={{ display: 'block', color: 'var(--ink)' }}>{q == null ? '–' : (lvl === 'SC' ? '≈ ' : '') + fmtQ(q)}</span>
                  {(q == null || lvl === 'A') && <span style={{ display: 'block', fontSize: 12, color: 'var(--ink-2)', marginTop: 2 }}>{q == null ? 'Mängd saknas' : 'Inte i underlaget'}</span>}
                </span>
                <span style={{ color: 'var(--ink-2)' }}>{p.unit}</span>
                <span style={{ display: 'flex', flexDirection: 'column', gap: 4, minWidth: 0 }}>
                  {brand ? (
                    <>
                      <span style={{ color: 'var(--ink)' }}>{brand.name}</span>
                      {brand.src && <button className="b num" onClick={() => openRef(brand.src!)} style={{ display: 'inline-flex', alignItems: 'center', gap: 5, fontSize: 12, color: 'var(--ink-2)', textAlign: 'left' }}>{label(brand.src)}</button>}
                      {brand.eq && (
                        <button className="b" onClick={() => openRef(brand.eq!)} style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 12, color: 'var(--ink)', textAlign: 'left' }}>
                          <span style={{ fontSize: 12, color: 'var(--ink)', boxShadow: 'inset 0 0 0 1px rgba(0,0,0,.12)', borderRadius: 6, padding: '1px 7px' }}>eller likvärdigt</span>
                          <span className="num" style={{ color: 'var(--ink-2)' }}>{label(brand.eq)}</span>
                        </button>
                      )}
                    </>
                  ) : (
                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 7, color: 'var(--ink-2)' }}>
                      <span aria-hidden style={{ display: 'inline-block', width: 10, height: 10, borderRadius: 999, flex: 'none', background: 'linear-gradient(90deg,#D6BFA0 50%,transparent 50%)', boxShadow: 'inset 0 0 0 1.5px #D6BFA0' }} />Fabrikat anges inte
                    </span>
                  )}
                </span>
              </div>
            ))}
          </div></div>
        </section>
      ))}
    </div>
  )
}
