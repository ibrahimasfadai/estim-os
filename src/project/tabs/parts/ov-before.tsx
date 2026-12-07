// Owner: U2. Översikt: "Innan du lämnar anbud", "Grundmängder" and "Ingår / Ingår inte" (Main.dc.html tabOv 421–512).
import { useMemo } from 'react'
import { useProject } from '../../context'
import { fmtH, fmtNum, plural } from '../../../lib/format'
import { LV } from '../../../ui/level'
import { StatusGlyph } from '../../../ui/StatusGlyph'
import { Arrow, Chev, H2, fmtQ, useGoTab } from './ov-shared'

/** The largest assumed posts: what the hours rest on that the documents do not state. */
export function BeforeCard() {
  const { b, calc, sel } = useProject()
  const go = useGoTab()
  const rows = useMemo(() => b.posts
    .filter((p) => !p.outside && calc.posts[p.nr]?.inTotal && calc.posts[p.nr]?.lvl === 'A' && calc.posts[p.nr].h > 0)
    .sort((a, c) => calc.posts[c.nr].h - calc.posts[a.nr].h)
    .slice(0, 4), [b, calc])
  if (!rows.length && !calc.missing.length) return null
  const max = Math.max(1, ...rows.map((p) => calc.posts[p.nr].h))
  const pct = (h: number) => Math.max(1, Math.round((h / Math.max(1, calc.total)) * 100))
  return (
    <section aria-labelledby="befH" className="card" style={{ padding: '26px 30px 14px' }}>
      <H2 id="befH" pre="Innan du lämnar" strong="anbud" />
      <div style={{ marginTop: 10 }}>
        {rows.map((p, i) => {
          const c = calc.posts[p.nr]
          const on = sel === 'p:' + p.nr
          return (
            <button key={p.nr} className="b hov" data-testid={`ov-before-${p.nr}`} onClick={() => go('moment', 'p:' + p.nr)}
              style={{ display: 'grid', gridTemplateColumns: '30px minmax(0,1fr) 90px auto 16px', gap: 14, alignItems: 'center', width: '100%', padding: '14px 4px', borderTop: '1px solid var(--div)', textAlign: 'left', background: on ? 'rgba(23,22,43,.045)' : undefined }}>
              <span className="num" style={{ width: 24, height: 24, borderRadius: '50%', boxShadow: 'inset 0 0 0 1px rgba(23,22,43,.18)', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 12, color: 'var(--ink-2)' }}>{i + 1}</span>
              <span style={{ minWidth: 0 }}>
                <span style={{ display: 'block', fontSize: 14.5, lineHeight: 1.35 }}><span className="num">{p.nr}</span> {p.name}{c.q != null && p.unit !== '%' ? <span className="num">: {fmtQ(c.q)} {p.unit}</span> : null}</span>
                {(p.estimate?.basis || p.basis) && <span className="ell" style={{ display: 'block', fontSize: 12.5, color: 'var(--ink-2)', marginTop: 3 }}>{p.estimate?.basis || p.basis}</span>}
              </span>
              <span style={{ display: 'block', height: 4, borderRadius: 4, background: 'var(--line)' }}>
                <span style={{ display: 'block', height: '100%', width: `${Math.max(4, Math.round((c.h / max) * 100))}%`, borderRadius: 4, background: '#D6C3A6' }} />
              </span>
              <span style={{ textAlign: 'right' }}>
                <span className="num" style={{ display: 'block', fontSize: 24, fontWeight: 200, letterSpacing: '-0.02em', lineHeight: 1.1 }}>{fmtH(c.h)} h</span>
                <span className="num" style={{ display: 'block', fontSize: 12, color: 'var(--ink-2)', marginTop: 2 }}>{pct(c.h)} % av totalen</span>
              </span>
              <Chev />
            </button>
          )
        })}
        {calc.missing.length > 0 && (
          <button className="b hov" onClick={() => go('moment', 'p:' + calc.missing[0])}
            style={{ display: 'grid', gridTemplateColumns: '30px minmax(0,1fr) 16px', gap: 14, alignItems: 'center', width: '100%', padding: '14px 4px', borderTop: '1px solid var(--div)', textAlign: 'left' }}>
            <span style={{ width: 24, height: 24, borderRadius: '50%', boxShadow: 'inset 0 0 0 1.4px #D39484', display: 'flex', alignItems: 'center', justifyContent: 'center' }}><StatusGlyph kind="x" /></span>
            <span className="num" style={{ fontSize: 14.5 }}>{plural(calc.missing.length, 'post saknar', 'poster saknar')} mängd</span>
            <Chev />
          </button>
        )}
      </div>
    </section>
  )
}

/** Counted and stated quantities the hours rest on, largest first. */
export function GrundCard() {
  const { b, calc } = useProject()
  const go = useGoTab()
  const tiles = useMemo(() => b.posts
    .filter((p) => !p.outside && !p.pctOf && p.unit !== '%' && p.unit !== 'h' && (calc.posts[p.nr]?.lvl === 'R' || calc.posts[p.nr]?.lvl === 'B') && (calc.posts[p.nr]?.q ?? 0) > 1)
    .sort((a, c) => calc.posts[c.nr].h - calc.posts[a.nr].h)
    .slice(0, 6), [b, calc])
  if (!tiles.length) return null
  const short = (d: string) => b.docs.find((x) => x.id === d)?.short ?? d
  const srcOf = (nr: string) => {
    const p = b.posts.find((x) => x.nr === nr)!
    if (p.qFrom) return short(p.qFrom.doc)
    const r = p.qtyRefs?.[0] ?? p.refs[0]
    if (!r) return LV[calc.posts[nr].lvl].label
    return r.label ?? short(r.d) + (b.docs.find((x) => x.id === r.d)?.pages.length === 1 ? '' : ' s. ' + r.p)
  }
  const inTotal = b.posts.filter((p) => !p.outside)
  const by = (['B', 'R', 'A', 'I', 'SM'] as const).map((l) => [l, inTotal.filter((p) => (calc.posts[p.nr]?.lvl ?? p.lvl) === l).length] as const).filter(([, n]) => n > 0)
  const CHIP: Record<string, string> = { B: 'Står i underlaget', R: 'Räknade ur lista eller ritning', A: 'Antagna', I: 'Ifyllda av dig', SM: 'Saknar mängd' }
  return (
    <section aria-labelledby="qtyH" className="card soft" style={{ padding: '26px 30px 22px' }}>
      <h2 id="qtyH" style={{ margin: 0, fontSize: 22, fontWeight: 300, letterSpacing: '-0.01em' }}>Grundmängder</h2>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(190px,1fr))', columnGap: 28, marginTop: 8 }}>
        {tiles.map((p) => {
          const c = calc.posts[p.nr]
          return (
            <button key={p.nr} className="b" onClick={() => go('moment', 'p:' + p.nr)} data-testid={`ov-qty-${p.nr}`} style={{ display: 'flex', flexDirection: 'column', gap: 5, minWidth: 0, padding: '14px 2px', borderTop: '1px solid rgba(23,22,43,.07)', textAlign: 'left' }}>
              <span style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 10, minWidth: 0 }}>
                <span className="ell" style={{ fontSize: 14, minWidth: 0 }}>{p.name}</span>
                <span className="num" style={{ fontSize: 30, fontWeight: 200, letterSpacing: '-0.02em', lineHeight: 1, flex: 'none' }}>{fmtQ(c.q ?? 0)}</span>
              </span>
              <span style={{ display: 'flex', alignItems: 'center', gap: 7, minWidth: 0, fontSize: 12.5, color: 'var(--ink-2)' }}><StatusGlyph kind={LV[c.lvl].glyph} /><span className="ell num">{srcOf(p.nr)}</span></span>
            </button>
          )
        })}
      </div>
      <div style={{ borderTop: '1px solid rgba(23,22,43,.07)', marginTop: 4, paddingTop: 14 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 12 }}>
          <span style={{ fontSize: 14, fontWeight: 500 }}>Övriga mängder</span>
          <button className="b num" onClick={() => go('moment')} style={{ fontSize: 13, color: 'var(--ink-2)' }}>{plural(inTotal.length, 'post', 'poster')} i kalkylen <Arrow /></button>
        </div>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px 16px', marginTop: 10, fontSize: 12.5, color: 'var(--ink-2)' }}>
          {by.map(([l, n]) => (
            <span key={l} style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}><StatusGlyph kind={LV[l].glyph} /><span className="num" style={{ color: 'var(--ink)', fontWeight: 500 }}>{fmtNum(n)}</span>{CHIP[l]}</span>
          ))}
        </div>
      </div>
    </section>
  )
}

/** What is included and what is not, with the source next to each line. */
export function ScopeCard() {
  const { b } = useProject()
  const { scopeIn, scopeOut } = b.overview
  if (!scopeIn.length && !scopeOut.length) return null
  const split = (s: string) => { const i = s.lastIndexOf(' · '); return i > 0 ? [s.slice(0, i), s.slice(i + 3)] : [s, ''] }
  const col = (title: string, items: string[]) => (
    <div style={{ minWidth: 0 }}>
      <div className="lbl" style={{ marginBottom: 6 }}>{title}</div>
      {items.map((s, i) => {
        const [t, src] = split(s)
        return (
          <div key={i} style={{ display: 'flex', justifyContent: 'space-between', gap: 14, padding: '9px 0', borderTop: '1px solid var(--div)', fontSize: 13.5, lineHeight: 1.4 }}>
            <span style={{ minWidth: 0 }}>{t}</span>
            {src && <span className="num" style={{ flex: 'none', fontSize: 12.5, color: 'var(--ink-2)', whiteSpace: 'nowrap' }}>{src}</span>}
          </div>
        )
      })}
    </div>
  )
  return (
    <section aria-labelledby="scopeH" className="card glass" style={{ padding: '22px 28px 16px' }}>
      <h2 id="scopeH" style={{ margin: 0, fontSize: 15, fontWeight: 500 }}>Ingår och ingår inte</h2>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(340px,1fr))', gap: '18px 40px', marginTop: 14 }}>
        {scopeIn.length > 0 && col('Ingår i el', scopeIn)}
        {scopeOut.length > 0 && col('Ingår inte, eller behålls', scopeOut)}
      </div>
    </section>
  )
}
