// Owner: U2. Översikt: the Timmar card and, beside it, Bemanning och tidplan (map §8.2, §8.3).
import { useState } from 'react'
import { hasCalc, tSource, unknownPosts, unknownText } from '../../../lib/truth'
import { useProject } from '../../context'
import { tabOpen } from '../../../app/nav'
import { setSetting } from '../../../state/store'
import { weeksFor } from '../../../lib/calc'
import { fmtH, fmtNum, plural } from '../../../lib/format'
import { Arrow, Big, Dot, SEG_COLOR, SEG_ORDER, SegBar, fmtQ, kpiUnit, outsideText, segLabel, serieOf, useGoTab } from './ov-shared'
import { StatusGlyph } from '../../../ui/StatusGlyph'

export function HoursCard() {
  const { b, calc, st, review, edits } = useProject()
  const go = useGoTab()
  const legend = SEG_ORDER.filter((k) => calc.seg[k] > 0.05)
  const secKeys = calc.sections.filter((s) => s.posts.length).map((s) => s.k)
  const revN = secKeys.filter((k) => st.reviewed[k]).length
  const nextRev = secKeys.find((k) => !st.reviewed[k])
  const opts = calc.options.map((nr) => b.posts.find((p) => p.nr === nr)!).filter(Boolean)
  const nT = b.posts.filter((p) => p.unit !== '%' && !p.outside && p.t > 0 && (calc.posts[p.nr]?.q ?? 0) > 0).length
  const ser = serieOf(b, (nr) => calc.posts[nr]?.t ?? 0)
  const kpi = b.meta.kpi
  const lgh = kpi && kpiUnit(kpi.label) === 'lgh'
  const tLine = `Tider per enhet: ${tSource()} för ${nT} poster` + (!ser ? '' : ser.pct > 0 ? ` · serieeffekt −${fmtQ(ser.pct)} % i lägenheterna` : lgh ? ` · ingen serieeffekt för ${kpi.count} lika lägenheter` : '')
  const unknown = unknownPosts(b, calc)
  const outside = outsideText(opts.length, calc.outside)
  const flag = { display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 13.5, minHeight: 30, textAlign: 'left' } as const

  if (b.uncounted && !hasCalc(b)) return (
    <section aria-label="Timmar" className="card" style={{ padding: '28px 32px 26px', height: '100%' }}>
      <p data-testid="ov-total" style={{ margin: 0, fontSize: 28, fontWeight: 300, letterSpacing: '-0.02em', lineHeight: 1.25 }}>{b.uncounted}</p>
      <button className="b" onClick={() => go('krav')} style={{ ...flag, marginTop: 16 }}>Leveranskraven med källor <Arrow /></button>
    </section>
  )
  return (
    <section aria-label="Timmar" className="card" style={{ padding: '28px 32px 26px', height: '100%' }}>
      <span data-testid="ov-total"><Big n={fmtH(calc.total)} size={96} unitSize={32} ls="-0.045em" /></span>
      {b.uncounted && <p data-testid="ov-uncounted" style={{ margin: '10px 0 0', fontSize: 13.5, color: 'var(--danger)' }}>{b.uncounted}</p>}
      <div style={{ marginTop: 30 }}><SegBar seg={calc.seg} /></div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(118px,1fr))', gap: 12, marginTop: 16 }}>
        {legend.map((k) => (
          <div key={k} style={{ minWidth: 0 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 7, fontSize: 13.5, color: 'var(--ink-2)' }}><Dot c={SEG_COLOR[k]} />{segLabel(k)}</div>
            <div style={{ marginTop: 4 }}><Big n={fmtH(calc.seg[k])} size={28} unitSize={12} ls="-0.02em" /></div>
          </div>
        ))}
      </div>

      {edits === 'all' && <div style={{ display: 'grid', gridTemplateColumns: 'auto minmax(60px,1fr) auto', gap: 14, alignItems: 'center', marginTop: 22, padding: '12px 16px', borderRadius: 14, background: 'var(--soft)' }}>
        <span style={{ fontSize: 13.5 }}>Granskat av dig <span className="num" style={{ color: 'var(--ink-2)' }}>· {revN} av {secKeys.length} moment</span></span>
        <span style={{ display: 'block', height: 4, borderRadius: 4, background: 'var(--line)', overflow: 'hidden' }}>
          <span style={{ display: 'block', height: '100%', width: `${secKeys.length ? (revN / secKeys.length) * 100 : 0}%`, background: 'var(--ink)', borderRadius: 4 }} />
        </span>
        {nextRev
          ? <button className="b" onClick={() => go('moment', 's:' + nextRev)} style={{ fontSize: 13.5, whiteSpace: 'nowrap', minHeight: 32 }}>Fortsätt med moment {nextRev} <Arrow /></button>
          : <span style={{ fontSize: 13.5, color: 'var(--B-fg)', whiteSpace: 'nowrap' }}>Alla moment granskade</span>}
      </div>}

      {!review && tabOpen('installningar', false) ? (
        <button className="b" data-testid="ov-tline" onClick={() => go('installningar')} style={{ display: 'flex', alignItems: 'center', gap: 8, width: '100%', marginTop: 12, fontSize: 12.5, color: 'var(--ink-2)', textAlign: 'left', minHeight: 28 }}>
          <span className="num">{tLine}</span><span style={{ color: 'var(--ink)', marginLeft: 'auto', whiteSpace: 'nowrap' }}>Justera <Arrow /></span>
        </button>
      ) : (
        <div data-testid="ov-tline" className="num" style={{ display: 'flex', alignItems: 'center', marginTop: 12, fontSize: 12.5, color: 'var(--ink-2)', minHeight: 28 }}>{tLine}</div>
      )}

      {(opts.length > 0 || unknown.length > 0) && (
        <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-start', gap: 4, marginTop: 16 }}>
          {opts.length > 0 && (
            <button className="b" data-testid="ov-outside" onClick={() => go('moment', 'p:' + opts[0].nr)} style={flag}>
              <StatusGlyph kind="x" /><span className="num">{outside}</span><Arrow />
            </button>
          )}
          {unknown.length > 0 && (
            <button className="b" data-testid="ov-unknown" onClick={() => go('moment', 'p:' + unknown[0])} style={flag}>
              <StatusGlyph kind="x" /><span className="num">{unknownText(unknown.length)}</span><Arrow />
            </button>
          )}
        </div>
      )}
    </section>
  )
}

/** Beside the hours: the weeks on site for a crew the estimator tries out here, from the reading's crew. A compiled-in
 * project and a local run keep the count as their crew setting, which the Excel's crew line reads. A Finland result
 * saves only quantities (#226), so there the count lives on this page only, as in the design. */
export function CrewCard() {
  const { b, calc, id, edits } = useProject()
  const setting = b.settings.flatMap((g) => g.items).find((x) => x.id === 'mont')
  const min = setting?.min ?? 1, max = setting?.max ?? 80
  const [tried, setTried] = useState(calc.mont)
  if (!hasCalc(b)) return null
  const mont = edits === 'all' ? calc.mont : tried
  const set = (v: number) => { const m = Math.max(min, Math.min(max, v)); if (edits === 'all') setSetting(id, 'mont', m); else setTried(m) }
  const weeks = weeksFor(calc, mont)
  const tiles = [mont - 2, mont, mont + 2].filter((m) => m >= min && m <= max)
  const ib = { width: 36, height: 36, borderRadius: 999, color: 'var(--ink-2)', fontSize: 17, textAlign: 'center' } as const
  return (
    <section aria-label="Bemanning och tidplan" className="card soft" style={{ padding: '26px 28px', height: '100%', display: 'flex', flexDirection: 'column' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 12, flexWrap: 'wrap' }}>
        <span data-testid="ov-weeks"><Big n={`≈ ${fmtNum(weeks)}`} unit="veckor" size={96} unitSize={32} ls="-0.045em" /></span>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 2, borderRadius: 999, background: '#fff', padding: 3 }}>
          <button className="b hovp" onClick={() => set(mont - 1)} disabled={mont <= min} aria-label="Färre montörer" style={ib}>−</button>
          <span className="num" data-testid="ov-mont" style={{ padding: '0 6px', fontSize: 14.5, fontWeight: 400, whiteSpace: 'nowrap' }}>{plural(mont, 'montör', 'montörer')}</span>
          <button className="b hovp" onClick={() => set(mont + 1)} disabled={mont >= max} aria-label="Fler montörer" style={ib}>+</button>
        </span>
      </div>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 'auto', paddingTop: 24 }}>
        {tiles.map((m) => (
          <button key={m} className="b" aria-pressed={m === mont} onClick={() => set(m)}
            style={{ display: 'flex', flexDirection: 'column', gap: 2, flex: 1, minWidth: 96, padding: '11px 14px', borderRadius: 14, textAlign: 'left', fontSize: 12, color: 'var(--ink-2)', background: m === mont ? '#fff' : '#ECEBE7', boxShadow: m === mont ? 'inset 0 0 0 1.5px var(--ink)' : undefined }}>
            <span className="num">{plural(m, 'montör', 'montörer')}</span>
            <span className="num" style={{ fontSize: 22, fontWeight: 200, color: 'var(--ink)' }}>{fmtNum(weeksFor(calc, m))} v</span>
          </button>
        ))}
      </div>
    </section>
  )
}
