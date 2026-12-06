// Owner: U2. Översikt: "Vad ska göras" section bars linking to Moment (Main.dc.html 488–503).
import { useProject } from '../../context'
import { fmtH, fmtNum, plural } from '../../../lib/format'
import { Chev, Dot, H2, SEG_COLOR, SEG_LABEL, SEG_ORDER, SegBar, useGoTab } from './ov-shared'

export function MomentsCard() {
  const { b, calc, st } = useProject()
  const go = useGoTab()
  const secs = calc.sections.filter((s) => s.posts.some((nr) => !b.posts.find((p) => p.nr === nr)?.outside))
  const max = Math.max(1, ...secs.map((s) => s.h))
  const revN = secs.filter((s) => st.reviewed[s.k]).length
  const used = SEG_ORDER.filter((k) => calc.seg[k] > 0.05)
  return (
    <section aria-labelledby="momH" className="card soft" style={{ padding: '26px 30px 14px' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', gap: 12, marginBottom: 10, flexWrap: 'wrap' }}>
        <div>
          <H2 id="momH" pre="Vad ska" strong="göras" />
          <div className="lbl" style={{ marginTop: 5 }}>Klicka på ett moment för att granska posterna. <span className="num" style={{ color: 'var(--ink)' }}>{revN} av {secs.length}</span> granskade.</div>
        </div>
        <div style={{ display: 'flex', gap: 14, alignItems: 'center', fontSize: 13, color: 'var(--ink-2)', flexWrap: 'wrap' }}>
          {used.map((k) => <span key={k} style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}><Dot c={SEG_COLOR[k]} />{SEG_LABEL[k][0]}</span>)}
        </div>
      </div>
      {secs.map((s) => {
        const ps = b.posts.filter((p) => p.sec === s.k && !p.outside)
        const big = [...ps].sort((a, c) => (calc.posts[c.nr]?.h ?? 0) - (calc.posts[a.nr]?.h ?? 0))[0]
        const bigH = big ? calc.posts[big.nr].h : 0
        const revd = !!st.reviewed[s.k]
        return (
          <button key={s.k} className="b" data-testid={`ov-sec-${s.k}`} onClick={() => go('moment', 's:' + s.k)}
            style={{ display: 'grid', gridTemplateColumns: '26px minmax(150px,250px) minmax(0,1fr) 84px 14px', gap: 16, alignItems: 'center', width: '100%', minHeight: 62, padding: '10px 0', borderTop: '1px solid rgba(23,22,43,.07)' }}>
            <span style={{ display: 'flex', alignItems: 'center' }}>
              {revd
                ? <span title="Granskat av dig" style={{ width: 20, height: 20, borderRadius: '50%', background: 'var(--ink)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}><svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d="M5 12l5 5 9-10" /></svg></span>
                : <span className="num" style={{ fontSize: 13.5, color: 'var(--ink-2)' }}>{s.k}</span>}
            </span>
            <span style={{ minWidth: 0 }}>
              <span style={{ display: 'block', fontSize: 15, lineHeight: 1.35 }}>{s.name}</span>
              <span style={{ display: 'flex', gap: '2px 10px', fontSize: 12.5, color: 'var(--ink-2)', marginTop: 3, minWidth: 0 }}>
                <span className="num" style={{ flex: 'none' }}>{plural(ps.length, 'post', 'poster')}</span>
                {big && ps.length > 1 && bigH > 0 && <span className="ell num" style={{ minWidth: 0 }}>störst: {big.name}, {fmtH(bigH)} h</span>}
              </span>
            </span>
            <span style={{ display: 'block', minWidth: 0 }}><SegBar seg={s.seg} height={18} gap={3} radius={5} width={`${Math.max(2, Math.round((s.h / max) * 100))}%`} /></span>
            <span className="num" style={{ textAlign: 'right', fontSize: 24, fontWeight: 200, letterSpacing: '-0.02em' }}>{fmtH(s.h)}<span style={{ fontSize: 11, fontWeight: 300, letterSpacing: 0, verticalAlign: 'top', marginLeft: 2 }}>h</span></span>
            <Chev />
          </button>
        )
      })}
    </section>
  )
}
