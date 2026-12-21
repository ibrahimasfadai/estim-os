// Owner: U2. Översikt: hours hero and crew card (Main.dc.html tabOv 389–436).
import { assumedNote, kravKey, leftOutNote, tSource, unknownPosts, unknownText, unreadNote } from '../../../lib/truth'
import { useProject } from '../../context'
import { tabOpen } from '../../../app/nav'
import { setSetting } from '../../../state/store'
import { fmtH, plural } from '../../../lib/format'
import { Arrow, Big, crewSpan, Dot, ONLY_ASSUMED, SEG_COLOR, SEG_ORDER, SegBar, fmtH1, fmtQ, kpiUnit, segLabel, serieOf, useGoTab } from './ov-shared'
import { StatusGlyph } from '../../../ui/StatusGlyph'

export function HoursCard() {
  const { b, calc, files, st, review, edits } = useProject()
  const go = useGoTab()
  const legend = SEG_ORDER.filter((k) => calc.seg[k] > 0.05)
  const secKeys = calc.sections.filter((s) => s.posts.length).map((s) => s.k)
  const revN = secKeys.filter((k) => st.reviewed[k]).length
  const nextRev = secKeys.find((k) => !st.reviewed[k])
  const opts = calc.options.map((nr) => b.posts.find((p) => p.nr === nr)!).filter(Boolean)
  const optLetters = opts.map((p) => p.option).filter(Boolean) as string[]
  const nT = b.posts.filter((p) => p.unit !== '%' && !p.outside && p.t > 0 && (calc.posts[p.nr]?.q ?? 0) > 0).length
  const ser = serieOf(b, (nr) => calc.posts[nr]?.t ?? 0)
  const kpi = b.meta.kpi
  const tLine = `Tider per enhet: ${tSource()} för ${nT} poster` + (ser ? (ser.pct > 0 ? ` · serieeffekt −${fmtQ(ser.pct)} % i lägenheterna` : ` · ingen serieeffekt${kpi && kpiUnit(kpi.label) === 'lgh' ? ` för ${kpi.count} lika lägenheter` : ''}`) : '')
  const unknown = unknownPosts(b, calc)
  const assumed = assumedNote(b, calc), leftOut = leftOutNote(b, calc), unread = unreadNote(files)
  const total = <span data-testid="ov-total"><Big n={fmtH(calc.total)} size={96} unitSize={32} ls="-0.045em" /></span>
  const optTxt = optLetters.length ? (optLetters.length === 1 ? `Option ${optLetters[0]}` : `Optioner ${optLetters.slice(0, -1).join(', ')} och ${optLetters[optLetters.length - 1]}`) : plural(opts.length, 'post', 'poster')

  return (
    <section aria-label="Timmar" className="card" style={{ padding: '28px 32px 26px', height: '100%' }}>
      {assumed || leftOut || unread ? (
        <div style={{ display: 'flex', alignItems: 'flex-end', gap: '8px 28px', flexWrap: 'wrap' }}>
          {total}
          <span data-testid="ov-total-notes" className="num" style={{ display: 'flex', flexDirection: 'column', gap: 4, paddingBottom: 14, fontSize: 14, color: 'var(--ink-2)' }}>
            {assumed && (
              <button className="b" data-testid="ov-assumed" onClick={() => go('moment', null, ONLY_ASSUMED)} style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 14, color: 'var(--ink)', textAlign: 'left', minHeight: 28 }}>
                <StatusGlyph kind="half" /><span>{assumed}</span><Arrow />
              </button>
            )}
            {leftOut && <span>{leftOut}</span>}
            {unread && <span data-testid="ov-total-unread">{unread}</span>}
          </span>
        </div>
      ) : total}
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
          ? <button className="b" onClick={() => go('moment', 's:' + nextRev)} style={{ fontSize: 13.5, whiteSpace: 'nowrap', minHeight: 32 }}>{revN ? 'Fortsätt med' : 'Börja med'} moment {nextRev} <Arrow /></button>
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
        <div style={{ display: 'flex', flexDirection: 'column', gap: 4, marginTop: 16 }}>
          {opts.length > 0 && (
            <button className="b" onClick={() => go('moment', 'p:' + opts[0].nr)} style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 13.5, minHeight: 30 }}>
              <StatusGlyph kind="ring" />
              <span className="num">{optTxt} utanför totalen · {fmtH1(calc.outside)} h</span><Arrow />
            </button>
          )}
          {unknown.length > 0 && (
            <button className="b" onClick={() => go('moment', 'p:' + unknown[0])} style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 13.5, minHeight: 30 }}>
              <StatusGlyph kind="x" />
              <span className="num">{unknownText(unknown.length)}</span><Arrow />
            </button>
          )}
        </div>
      )}
    </section>
  )
}

/** First card on Översikt: time on site with the crew stepper, and what is missing in the documents. */
export function TimeCard() {
  const { b, calc, id, edits } = useProject()
  const setting = b.settings.flatMap((g) => g.items).find((x) => x.id === 'mont')
  const min = setting?.min ?? 1, max = setting?.max ?? 40
  const mont = calc.mont
  const set = (v: number) => setSetting(id, 'mont', Math.max(min, Math.min(max, v)))
  const span = crewSpan(calc, mont)
  const n = (k: string) => b.flags.filter((f) => f.kind === k).length
  const rows: [string, number][] = [['Handlingar som saknas', n('saknas')], ['Uppgifter som går isär', n('motstrid')], ['Leveranskrav utan post', b.krav.filter((k) => kravKey(k) === 'utan').length]]
  const leftOut = leftOutNote(b, calc)
  const ib = { width: 30, height: 30, borderRadius: 999, background: 'var(--chip)', color: 'var(--ink-2)', fontSize: 16, textAlign: 'center' as const }
  return (
    <section aria-label="Tid, underlag och utskick" className="card" style={{ padding: '6px 28px 18px' }}>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(220px,1fr))' }}>
        <div style={{ padding: '18px 20px 4px 0' }}>
          <div style={{ fontSize: 13, color: 'var(--ink-2)' }}>Tid på plats</div>
          <div style={{ display: 'flex', alignItems: 'baseline', gap: 6, marginTop: 8 }}>
            <span className="num" data-testid="ov-weeks" style={{ fontSize: 30, fontWeight: 300, letterSpacing: '-0.02em' }}>≈ {span.n}</span>
            <span style={{ fontSize: 14, color: 'var(--ink-2)' }}>{span.unit}</span>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginTop: 10 }}>
            {edits === 'all' && <button className="b hovp" onClick={() => set(mont - 1)} disabled={mont <= min} aria-label="Färre montörer" style={ib}>−</button>}
            <span className="num" data-testid="ov-mont" style={{ fontSize: 13.5 }}>{plural(mont, 'montör', 'montörer')} · {fmtH(calc.total)} h</span>
            {edits === 'all' && <button className="b hovp" onClick={() => set(mont + 1)} disabled={mont >= max} aria-label="Fler montörer" style={ib}>+</button>}
          </div>
          {leftOut && <div data-testid="ov-mont-note" className="num" style={{ fontSize: 12.5, color: 'var(--ink-2)', marginTop: 8 }}>{leftOut}</div>}
        </div>
        <div style={{ padding: '18px 20px 4px', borderLeft: '1px solid var(--line)' }}>
          <div style={{ fontSize: 13, color: 'var(--ink-2)' }}>Underlaget</div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 7, marginTop: 10, fontSize: 13.5 }}>
            {rows.map(([l, v]) => <span key={l} style={{ display: 'flex', justifyContent: 'space-between', gap: 10 }}><span>{l}</span><span className="num">{v}</span></span>)}
          </div>
        </div>
      </div>
    </section>
  )
}
