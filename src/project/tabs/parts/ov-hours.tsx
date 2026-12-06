// Owner: U2. Översikt: hours hero and crew card (Main.dc.html tabOv 389–436).
import { useProject } from '../../context'
import { setSetting } from '../../../state/store'
import { fmtH, fmtNum, plural } from '../../../lib/format'
import { Arrow, Big, crewSpan, Dot, SEG_COLOR, SEG_LABEL, SEG_ORDER, SegBar, fmtH1, kpiUnit, useGoTab } from './ov-shared'
import { StatusGlyph } from '../../../ui/StatusGlyph'

export function HoursCard() {
  const { b, calc, st } = useProject()
  const go = useGoTab()
  const nPosts = b.posts.filter((p) => !p.outside).length
  const nSecs = b.sections.filter((s) => b.posts.some((p) => p.sec === s.k)).length
  const unit = kpiUnit(b.meta.kpi.label)
  const legend = SEG_ORDER.filter((k) => calc.seg[k] > 0.05)
  const secKeys = calc.sections.filter((s) => s.posts.length).map((s) => s.k)
  const revN = secKeys.filter((k) => st.reviewed[k]).length
  const nextRev = secKeys.find((k) => !st.reviewed[k])
  const opts = calc.options.map((nr) => b.posts.find((p) => p.nr === nr)!).filter(Boolean)
  const optLetters = opts.map((p) => p.option).filter(Boolean) as string[]
  const optTxt = optLetters.length ? (optLetters.length === 1 ? `Option ${optLetters[0]}` : `Optioner ${optLetters.slice(0, -1).join(', ')} och ${optLetters[optLetters.length - 1]}`) : plural(opts.length, 'post', 'poster')

  return (
    <section aria-label="Timmar" className="card" style={{ padding: '28px 32px 26px', height: '100%' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 18, flexWrap: 'wrap' }}>
        <div style={{ minWidth: 0 }}>
          <div className="lbl">Beräknad arbetstid</div>
          <div style={{ marginTop: 14 }}>
            <span data-testid="ov-total"><Big n={fmtH(calc.total)} size={96} unitSize={32} ls="-0.045em" /></span>
          </div>
          <div className="num lbl" style={{ marginTop: 14 }}>
            {nPosts} poster i {nSecs} moment
            {unit && b.meta.kpi.count > 0 && <> · {fmtH1(calc.total / b.meta.kpi.count)} h per {unit}</>}
          </div>
        </div>
        <div style={{ textAlign: 'right', minWidth: 180 }}>
          <div className="lbl">Står i underlaget</div>
          <div style={{ marginTop: 8 }}><Big n={fmtH(calc.stated)} size={44} unitSize={15} /></div>
          <div className="num lbl" style={{ marginTop: 6, lineHeight: 1.45 }}>av {fmtH(calc.total)} h är bekräftat<br />eller räknat ur ritning</div>
        </div>
      </div>

      <div className="lbl" style={{ marginTop: 28 }}>Varifrån timmarna kommer</div>
      <div style={{ marginTop: 10 }}><SegBar seg={calc.seg} /></div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(118px,1fr))', gap: 12, marginTop: 16 }}>
        {legend.map((k) => (
          <div key={k} style={{ minWidth: 0 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 7, fontSize: 13.5, color: 'var(--ink-2)' }}><Dot c={SEG_COLOR[k]} />{SEG_LABEL[k][0]}</div>
            <div style={{ marginTop: 4 }}><Big n={fmtH(calc.seg[k])} size={28} unitSize={12} ls="-0.02em" /></div>
            <div style={{ fontSize: 12.5, color: 'var(--ink-2)', marginTop: 2 }}>{SEG_LABEL[k][1]}</div>
          </div>
        ))}
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'auto minmax(60px,1fr) auto', gap: 14, alignItems: 'center', marginTop: 22, padding: '12px 16px', borderRadius: 14, background: 'var(--soft)' }}>
        <span style={{ fontSize: 13.5 }}>Granskat av dig <span className="num" style={{ color: 'var(--ink-2)' }}>· {revN} av {secKeys.length} moment</span></span>
        <span style={{ display: 'block', height: 4, borderRadius: 4, background: 'var(--line)', overflow: 'hidden' }}>
          <span style={{ display: 'block', height: '100%', width: `${secKeys.length ? (revN / secKeys.length) * 100 : 0}%`, background: 'var(--ink)', borderRadius: 4 }} />
        </span>
        {nextRev
          ? <button className="b" onClick={() => go('moment', 's:' + nextRev)} style={{ fontSize: 13.5, whiteSpace: 'nowrap', minHeight: 32 }}>{revN ? 'Fortsätt med' : 'Börja med'} moment {nextRev} <Arrow /></button>
          : <span style={{ fontSize: 13.5, color: 'var(--B-fg)', whiteSpace: 'nowrap' }}>Alla moment granskade</span>}
      </div>

      {(opts.length > 0 || calc.missing.length > 0) && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 4, marginTop: 16 }}>
          {opts.length > 0 && (
            <button className="b" onClick={() => go('moment', 'p:' + opts[0].nr)} style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 13.5, minHeight: 30 }}>
              <StatusGlyph kind="ring" />
              <span className="num">{optTxt} utanför totalen · {fmtH1(calc.outside)} h</span><Arrow />
            </button>
          )}
          {calc.missing.length > 0 && (
            <button className="b" onClick={() => go('moment', 'p:' + calc.missing[0])} style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 13.5, minHeight: 30 }}>
              <StatusGlyph kind="x" />
              <span className="num">{plural(calc.missing.length, 'post saknar', 'poster saknar')} mängd och räknas utanför totalen</span><Arrow />
            </button>
          )}
        </div>
      )}
    </section>
  )
}

export function CrewCard() {
  const { b, calc, id } = useProject()
  const setting = b.settings.flatMap((g) => g.items).find((x) => x.id === 'mont')
  const min = setting?.min ?? 1, max = setting?.max ?? 40
  const mont = calc.mont
  const set = (v: number) => setSetting(id, 'mont', Math.max(min, Math.min(max, v)))
  const span = (m: number) => crewSpan(calc, m)
  const alts = [mont - 2, mont, mont + 2].filter((m) => m >= min && m <= max)
  const off = b.sections.filter((s) => calc.offsite.includes(s.k)).map((s) => s.name.split(/[ ,]/)[0].toLowerCase())
  const offTxt = off.length ? ` ${off[0][0].toUpperCase() + off[0].slice(1)} är inte inräknad.` : ''
  return (
    <section aria-labelledby="crewH" className="card soft" style={{ padding: '26px 28px', height: '100%', display: 'flex', flexDirection: 'column' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 12 }}>
        <div>
          <h2 id="crewH" style={{ margin: 0, fontSize: 17, fontWeight: 400 }}>Bemanning och tidplan</h2>
          <div className="lbl" style={{ marginTop: 4, maxWidth: 300, lineHeight: 1.45 }}>{fmtNum(calc.hoursPerWeek)} h per montör och vecka på arbetsplatsen.{offTxt}</div>
        </div>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 2, borderRadius: 999, background: '#fff', padding: 3, flex: 'none' }}>
          <button className="b" onClick={() => set(mont - 1)} disabled={mont <= min} aria-label="Färre montörer" style={{ width: 36, height: 36, borderRadius: 999, color: 'var(--ink-2)', textAlign: 'center', fontSize: 17 }}>−</button>
          <span className="num" data-testid="ov-mont" style={{ padding: '0 6px', fontSize: 14.5, whiteSpace: 'nowrap' }}>{plural(mont, 'montör', 'montörer')}</span>
          <button className="b" onClick={() => set(mont + 1)} disabled={mont >= max} aria-label="Fler montörer" style={{ width: 36, height: 36, borderRadius: 999, color: 'var(--ink-2)', textAlign: 'center', fontSize: 17 }}>+</button>
        </span>
      </div>
      <div style={{ display: 'flex', alignItems: 'baseline', gap: 12, marginTop: 26 }} data-testid="ov-weeks">
        <span className="num" style={{ fontSize: 72, fontWeight: 200, letterSpacing: '-0.04em', lineHeight: 1 }}>≈ {span(mont).n}</span>
        <span style={{ fontSize: 20, fontWeight: 300 }}>{span(mont).unit}</span>
      </div>
      <div className="num lbl" style={{ marginTop: 8 }}>{fmtH(calc.siteHours)} h på arbetsplatsen</div>
      <div style={{ marginTop: 'auto', paddingTop: 24 }}>
        <div className="lbl" style={{ marginBottom: 8 }}>Jämför bemanning</div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          {alts.map((m) => {
            const on = m === mont
            return (
              <button key={m} className="b" onClick={() => set(m)} aria-pressed={on} style={{ display: 'flex', flexDirection: 'column', gap: 2, borderRadius: 14, padding: '10px 14px', minWidth: 104, background: on ? '#fff' : '#ECEBE7', boxShadow: on ? 'inset 0 0 0 1.5px var(--ink)' : 'none', fontSize: 13, color: 'var(--ink-2)' }}>
                <span>{plural(m, 'montör', 'montörer')}</span>
                <span className="num" style={{ fontSize: 22, fontWeight: 200, color: 'var(--ink)' }}>{span(m).n} {span(m).short}</span>
              </button>
            )
          })}
        </div>
      </div>
    </section>
  )
}
