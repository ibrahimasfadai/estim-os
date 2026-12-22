// Owner: U2. Översikt: "Inte i underlaget", "Mängdberäkning" and "Ingår och ingår inte" (map §8.4, §8.5, §8.7).
import { useMemo } from 'react'
import { useProject } from '../../context'
import { fmtH, fmtNum, plural } from '../../../lib/format'
import { refLabel } from '../../../lib/refs'
import { LV } from '../../../ui/level'
import type { RuntimeLvl } from '../../../types/bundle'
import { assumedPosts, uncountedPost, unknownPosts, unknownQty, unknownText } from '../../../lib/truth'
import { StatusGlyph } from '../../../ui/StatusGlyph'
import { Arrow, Chev, H3, fmtQ, outsideText, useGoTab } from './ov-shared'

/** The design's chips under Övriga mängder (map §8.5): a quantity the estimator set or filled counts with "Ifyllda
 * av dig", one that is missing or waits for a quote with "Saknar mängd eller offert". */
type Chip = 'B' | 'R' | 'A' | 'I' | 'SM'
const CHIP: Record<Chip, string> = { B: 'Står i underlaget', R: 'Räknat ur ritning eller lista', A: 'Inte i underlaget', I: 'Ifyllda av dig', SM: 'Saknar mängd eller offert' }
const CHIP_OF: Record<RuntimeLvl, Chip> = { B: 'B', R: 'R', A: 'A', I: 'I', SC: 'I', SM: 'SM', SP: 'SM', EXT: 'SM' }

/** The largest assumed posts: what the hours rest on that the documents do not state; then, as the Timmar card names
 * them, the posts outside the total and those without a quantity. */
export function BeforeCard() {
  const { b, calc, sel } = useProject()
  const go = useGoTab()
  const rows = useMemo(() => assumedPosts(b, calc).map((nr) => b.posts.find((p) => p.nr === nr)!)
    .filter((p) => p.unit !== '%')
    .sort((a, c) => calc.posts[c.nr].h - calc.posts[a.nr].h)
    .slice(0, 3), [b, calc])
  const unknown = unknownPosts(b, calc)
  if (!rows.length && !unknown.length) return null
  const flag = (text: string, nr: string, testId: string) => (
    <button className="b hov" data-testid={testId} onClick={() => go('moment', 'p:' + nr)}
      style={{ display: 'grid', gridTemplateColumns: '30px minmax(0,1fr) 16px', gap: 14, alignItems: 'center', width: '100%', padding: '14px 4px', borderTop: '1px solid var(--div)', textAlign: 'left' }}>
      <span style={{ width: 24, height: 24, borderRadius: '50%', boxShadow: 'inset 0 0 0 1.4px #D39484', display: 'flex', alignItems: 'center', justifyContent: 'center' }}><StatusGlyph kind="x" /></span>
      <span className="num" style={{ fontSize: 14.5 }}>{text}</span>
      <Chev />
    </button>
  )
  const max = Math.max(1, ...rows.map((p) => calc.posts[p.nr].h))
  const pct = (h: number) => Math.round((h / Math.max(1, calc.total)) * 100)
  return (
    <section aria-labelledby="befH" className="card" style={{ padding: '26px 30px 14px', height: '100%' }}>
      <H3 id="befH">Inte i underlaget</H3>
      <div style={{ marginTop: 10 }}>
        {rows.map((p, i) => {
          const c = calc.posts[p.nr]
          const on = sel === 'p:' + p.nr
          return (
            <button key={p.nr} className="b hov" data-testid={`ov-before-${p.nr}`} onClick={() => go('moment', 'p:' + p.nr)}
              style={{ display: 'grid', gridTemplateColumns: '30px minmax(0,1fr) 90px auto 16px', gap: 14, alignItems: 'center', width: '100%', padding: '14px 4px', borderTop: '1px solid var(--div)', textAlign: 'left', background: on ? 'rgba(23,22,43,.045)' : undefined }}>
              <span className="num" style={{ width: 24, height: 24, borderRadius: '50%', boxShadow: 'inset 0 0 0 1px rgba(23,22,43,.18)', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 12, color: 'var(--ink-2)' }}>{i + 1}</span>
              <span style={{ minWidth: 0 }}>
                <span style={{ display: 'block', fontSize: 14.5, lineHeight: 1.35, overflowWrap: 'anywhere' }}><span className="num">{p.nr}</span> {p.name}{c.q != null && p.unit !== '%' ? <span className="num">: {fmtQ(c.q)} {p.unit}</span> : null}</span>
                {p.note && <span style={{ display: 'block', fontSize: 12.5, color: 'var(--ink-2)', lineHeight: 1.45, marginTop: 3, overflowWrap: 'anywhere' }}>{p.note}</span>}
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
        {calc.options.length > 0 && flag(outsideText(calc.options.length, calc.outside), calc.options[0], 'ov-before-outside')}
        {unknown.length > 0 && flag(unknownText(unknown.length), unknown[0], 'ov-before-unknown')}
      </div>
    </section>
  )
}

/** Counted and stated quantities the hours rest on, largest first, each with its source; then every post counted by
 * where its quantity comes from. */
export function GrundCard() {
  const { b, calc, doc } = useProject()
  const go = useGoTab()
  const tiles = useMemo(() => b.posts
    .filter((p) => !p.outside && !p.pctOf && p.unit !== '%' && p.unit !== 'h' && (calc.posts[p.nr]?.lvl === 'R' || calc.posts[p.nr]?.lvl === 'B') && (calc.posts[p.nr]?.q ?? 0) > 1)
    .sort((a, c) => calc.posts[c.nr].h - calc.posts[a.nr].h)
    .slice(0, 6), [b, calc])
  const inTotal = b.posts.filter((p) => !p.outside && !uncountedPost(p))
  const chipOf = (nr: string, lvl: RuntimeLvl): Chip => { const c = calc.posts[nr]; return c && unknownQty(c) ? 'SM' : CHIP_OF[c?.lvl ?? lvl] }
  const by = (Object.keys(CHIP) as Chip[]).map((l) => [l, inTotal.filter((p) => chipOf(p.nr, p.lvl) === l).length] as const).filter(([, n]) => n > 0)
  return (
    <section aria-labelledby="qtyH" className="card soft" style={{ padding: '26px 30px 22px', height: '100%' }}>
      <H3 id="qtyH">Mängdberäkning</H3>
      {tiles.length > 0 && <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(190px,1fr))', columnGap: 28, marginTop: 8 }}>
        {tiles.map((p) => {
          const c = calc.posts[p.nr]
          const ref = p.qtyRefs?.[0] ?? p.refs[0]
          return (
            <button key={p.nr} className="b" onClick={() => go('moment', 'p:' + p.nr)} data-testid={`ov-qty-${p.nr}`} style={{ display: 'flex', flexDirection: 'column', gap: 5, minWidth: 0, padding: '14px 2px', borderTop: '1px solid rgba(23,22,43,.07)', textAlign: 'left' }}>
              <span style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 10, minWidth: 0 }}>
                <span className="ell" style={{ fontSize: 14, minWidth: 0 }}>{p.name}</span>
                <span className="num" style={{ fontSize: 30, fontWeight: 200, letterSpacing: '-0.02em', lineHeight: 1, flex: 'none' }}>{fmtQ(c.q ?? 0)}</span>
              </span>
              {ref && <span style={{ display: 'flex', alignItems: 'center', gap: 7, minWidth: 0, fontSize: 12, color: 'var(--ink-2)' }}><StatusGlyph kind={LV[c.lvl].glyph} /><span className="ell num">{refLabel(ref, (d) => doc(d)?.short ?? d)}</span></span>}
            </button>
          )
        })}
      </div>}
      <div style={{ borderTop: '1px solid rgba(23,22,43,.07)', marginTop: 4, paddingTop: 14 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 12 }}>
          <span style={{ fontSize: 14, fontWeight: 500 }}>Övriga mängder</span>
          <button className="b num" onClick={() => go('moment')} style={{ fontSize: 13, color: 'var(--ink-2)' }}>{plural(inTotal.length, 'post', 'poster')} i kalkylen <Arrow /></button>
        </div>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px 16px', marginTop: 10, fontSize: 12.5, color: 'var(--ink-2)' }}>
          {by.map(([l, n]) => (
            <span key={l} style={{ display: 'inline-flex', alignItems: 'center', gap: 6, whiteSpace: 'nowrap' }}><StatusGlyph kind={LV[l].glyph} /><span className="num" style={{ color: 'var(--ink)', fontWeight: 500 }}>{fmtNum(n)}</span>{CHIP[l]}</span>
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
          <div key={i} style={{ padding: '10px 0', borderBottom: '1px solid var(--div)', lineHeight: 1.4, overflowWrap: 'anywhere' }}>
            <span style={{ display: 'block', fontSize: 13.5 }}>{t}</span>
            {src && <span className="num" style={{ display: 'block', fontSize: 12, color: 'var(--ink-2)', marginTop: 2 }}>{src}</span>}
          </div>
        )
      })}
    </div>
  )
  return (
    <section aria-labelledby="scopeH" className="card" style={{ padding: '22px 28px 16px' }}>
      <h2 id="scopeH" style={{ margin: 0, fontSize: 15, fontWeight: 500 }}>Ingår och ingår inte</h2>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(min(340px,100%),1fr))', gap: '18px 40px', marginTop: 14 }}>
        {scopeIn.length > 0 && col('Ingår i el', scopeIn)}
        {scopeOut.length > 0 && col('Ingår inte, eller behålls', scopeOut)}
      </div>
    </section>
  )
}
