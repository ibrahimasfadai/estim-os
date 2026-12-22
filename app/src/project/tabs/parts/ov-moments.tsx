// Owner: U2. Översikt: the Moment card, one row per section with its level bar, linking to Moment (map §8.6).
import { useProject } from '../../context'
import { fmtH, plural } from '../../../lib/format'
import { sectionUnknown, unknownPosts } from '../../../lib/truth'
import { Chev, Dot, H3, SEG_COLOR, SEG_ORDER, SegBar, fmtH1, segLabel, useGoTab } from './ov-shared'

export function MomentsCard() {
  const { b, calc, st } = useProject()
  const go = useGoTab()
  const secs = calc.sections.filter((s) => s.posts.some((nr) => !b.posts.find((p) => p.nr === nr)?.outside))
  const max = Math.max(1, ...secs.map((s) => s.h))
  const unknown = new Set(unknownPosts(b, calc))
  return (
    <section aria-labelledby="momH" className="card soft" style={{ padding: '26px 30px 14px' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, marginBottom: 10, flexWrap: 'wrap' }}>
        <H3 id="momH">Moment</H3>
        <div style={{ display: 'flex', gap: 14, alignItems: 'center', fontSize: 13, color: 'var(--ink-2)', flexWrap: 'wrap' }}>
          {SEG_ORDER.map((k) => <span key={k} style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}><Dot c={SEG_COLOR[k]} />{segLabel(k)}</span>)}
        </div>
      </div>
      {secs.map((s) => {
        const ps = b.posts.filter((p) => p.sec === s.k && !p.outside)
        const nOut = s.posts.filter((nr) => calc.options.includes(nr)).length
        const nMiss = ps.filter((p) => unknown.has(p.nr)).length
        const big = ps.map((p) => ({ name: p.name, h: calc.posts[p.nr]?.h ?? 0 })).sort((x, y) => y.h - x.h)[0]
        const revd = !!st.reviewed[s.k]
        return (
          <button key={s.k} className="b" data-testid={`ov-sec-${s.k}`} onClick={() => go('moment', 's:' + s.k)}
            style={{ display: 'grid', gridTemplateColumns: '26px minmax(180px,290px) minmax(0,1fr) 84px 14px', gap: 16, alignItems: 'center', width: '100%', minHeight: 62, padding: '10px 0', borderTop: '1px solid rgba(23,22,43,.07)', textAlign: 'left' }}>
            <span style={{ display: 'flex', alignItems: 'center' }}>
              {revd
                ? <span title="Granskat av dig" style={{ width: 20, height: 20, borderRadius: '50%', background: 'var(--ink)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}><svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d="M5 12l5 5 9-10" /></svg></span>
                : <span className="num" style={{ fontSize: 13.5, color: 'var(--ink-2)' }}>{s.k}</span>}
            </span>
            <span style={{ minWidth: 0 }}>
              <span style={{ display: 'block', fontSize: 15, lineHeight: 1.35, overflowWrap: 'anywhere' }}>{s.name}</span>
              <span style={{ display: 'flex', flexWrap: 'wrap', gap: '2px 10px', fontSize: 12.5, color: 'var(--ink-2)', marginTop: 3, minWidth: 0 }}>
                <span className="num">{plural(ps.length, 'post', 'poster')}</span>
                {nMiss > 0 && <span className="num" style={{ color: 'var(--danger)' }}>{nMiss} saknar mängd</span>}
                {nOut > 0 && <span className="num" style={{ color: 'var(--danger)' }}>{nOut} utanför kalkylen</span>}
                {big && big.h > 0 && ps.length > 1 && <span className="ell num" style={{ minWidth: 0, maxWidth: '100%' }}>störst: {big.name}, {fmtH1(big.h)} h</span>}
              </span>
            </span>
            <span style={{ display: 'block', minWidth: 0 }}><SegBar seg={s.seg} height={18} gap={3} radius={5} width={`${Math.max(2, Math.round((s.h / max) * 100))}%`} /></span>
            <span className="num" style={{ textAlign: 'right', fontSize: 24, fontWeight: 200, letterSpacing: '-0.02em' }}>{sectionUnknown(ps, calc) ? '–' : <>{fmtH(s.h)}<span style={{ fontSize: 11, fontWeight: 300, letterSpacing: 0, verticalAlign: 'top', marginLeft: 2 }}>h</span></>}</span>
            <Chev />
          </button>
        )
      })}
    </section>
  )
}
