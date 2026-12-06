// Owner: U2. Risker: the risk register in hours, plus the AF terms quoted verbatim.
import type { CSSProperties } from 'react'
import { Quote } from 'lucide-react'
import { useProject } from '../context'
import type { Handling, Risk, Term } from '../../types/bundle'
import { fmtH, fmtNum, plural } from '../../lib/format'
import { StatusGlyph } from '../../ui/StatusGlyph'
import { HANDLING, H2, MiniChip, useGoTab } from './parts/ov-shared'
import { useRefText } from './parts/mo-row'
import { riskRange, sumRange } from './parts/ri-range'

const COLS = 'minmax(0,1fr) 96px 104px 92px'
const HGLYPH: Record<Handling, Parameters<typeof StatusGlyph>[0]['kind']> = { kalkyl: 'check', forbehall: 'half', fraga: 'ring' }
const selStyle = (on: boolean): CSSProperties => (on ? { background: 'rgba(23,22,43,.045)', boxShadow: 'inset 2px 0 0 var(--ink)' } : {})

function HandlingTag({ h }: { h: Handling }) {
  return <span style={{ display: 'inline-flex', alignItems: 'center', gap: 7, fontSize: 13.5, color: 'var(--ink-2)', whiteSpace: 'nowrap' }}><StatusGlyph kind={HGLYPH[h]} />{HANDLING[h]}</span>
}

function RiskRow({ r }: { r: Risk }) {
  const { b, sel, select } = useProject()
  const go = useGoTab()
  const refText = useRefText()
  const qn = r.q ? b.questions.find((q) => q.id === r.q)?.n : undefined
  const on = sel === 'r:' + r.id
  const refs = [...new Map(r.refs.map((x) => [refText(x), x] as const)).entries()].slice(0, 3)
  const act = () => select('r:' + r.id)
  return (
    <div role="button" tabIndex={0} data-testid={`risk-${r.id}`} className="hov" onClick={act} onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); act() } }}
      style={{ display: 'grid', gridTemplateColumns: COLS, gap: 12, alignItems: 'start', padding: '14px 18px', borderTop: '1px solid var(--row)', cursor: 'pointer', ...selStyle(on) }}>
      <span style={{ minWidth: 0 }}>
        <span style={{ display: 'block', fontSize: 14.5, lineHeight: 1.35 }}>{r.title}</span>
        <span style={{ display: 'block', fontSize: 13, color: 'var(--ink-2)', lineHeight: 1.45, marginTop: 3 }}>{r.desc}</span>
        {refs.length > 0 && (
          <span style={{ display: 'flex', flexWrap: 'wrap', gap: 4, marginTop: 8 }}>
            {refs.map(([lab, ref]) => <MiniChip key={lab} onClick={() => select('r:' + r.id, ref)} title={ref.q}>{lab}</MiniChip>)}
          </span>
        )}
      </span>
      <span className="num" style={{ textAlign: 'right', fontSize: 14.5, lineHeight: '24px' }}>{riskRange(r.lo, r.hi)}</span>
      <span style={{ display: 'flex', flexDirection: 'column', gap: 4, alignItems: 'flex-start', lineHeight: '24px' }}>
        <HandlingTag h={r.handling} />
        {qn && <MiniChip mono onClick={() => go('fragor', 'q:' + r.q)}>Fråga {qn}</MiniChip>}
      </span>
      <span style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
        {r.posts.map((nr) => <MiniChip key={nr} mono onClick={() => go('moment', 'p:' + nr)}>{nr}</MiniChip>)}
        {!r.posts.length && <span style={{ fontSize: 13, color: 'var(--ink-2)', lineHeight: '24px' }}>Ingen post</span>}
      </span>
    </div>
  )
}

function TermRow({ t }: { t: Term }) {
  const { sel, select } = useProject()
  const on = sel === 't:' + t.id
  const act = () => select('t:' + t.id)
  return (
    <div role="button" tabIndex={0} data-testid={`term-${t.id}`} className="hov" onClick={act} onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); act() } }}
      style={{ padding: '16px 18px', borderTop: '1px solid var(--row)', cursor: 'pointer', ...selStyle(on) }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 12, flexWrap: 'wrap' }}>
        <span style={{ fontSize: 14.5, fontWeight: 500 }}>{t.title}</span>
        <HandlingTag h={t.handling} />
      </div>
      <div style={{ display: 'flex', gap: 10, marginTop: 10 }}>
        <Quote size={16} strokeWidth={1.6} style={{ flex: 'none', color: 'var(--faint)', marginTop: 2 }} />
        <blockquote style={{ margin: 0, fontSize: 15, lineHeight: 1.5, color: 'var(--ink)' }}>”{t.quote}”</blockquote>
      </div>
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap', marginTop: 10, paddingLeft: 26 }}>
        <MiniChip onClick={() => select('t:' + t.id, t.ref)} title={t.ref.q}>Citat ur AF s. {t.ref.p}</MiniChip>
        {t.note && <span style={{ fontSize: 13, color: 'var(--ink-2)', lineHeight: 1.45 }}>{t.note}</span>}
      </div>
    </div>
  )
}

export default function Risker() {
  const { b, calc } = useProject()
  const lo = b.risks.reduce((a, r) => a + r.lo, 0)
  const hi = b.risks.reduce((a, r) => a + r.hi, 0)
  const by = (['kalkyl', 'forbehall', 'fraga'] as Handling[]).map((h) => [h, b.risks.filter((r) => r.handling === h).length] as const).filter(([, n]) => n)
  const byTxt: Record<Handling, (n: number) => string> = { kalkyl: (n) => `${n} i kalkylen`, forbehall: (n) => plural(n, 'förbehåll', 'förbehåll'), fraga: (n) => plural(n, 'fråga', 'frågor') }
  const sorted = [...b.risks]
  return (
    <main style={{ padding: '22px 28px 64px', minWidth: 0 }}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 20, maxWidth: 1200 }}>
        <section className="card" style={{ padding: '24px 28px' }} data-testid="ri-summary">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', gap: 20, flexWrap: 'wrap' }}>
            <div>
              <div className="lbl">Utöver kalkylen</div>
              <div className="num" style={{ fontSize: 52, fontWeight: 200, letterSpacing: '-0.035em', lineHeight: 1.05, marginTop: 10 }}>{sumRange(lo, hi).replace(/ h$/, '')}<span style={{ fontSize: 18, fontWeight: 300, letterSpacing: 0, marginLeft: 6 }}>h</span></div>
              <div className="num lbl" style={{ marginTop: 8 }}>Kalkylen {fmtH(calc.total)} h · med alla risker {fmtH(calc.total + lo)}–{fmtH(calc.total + hi)} h</div>
            </div>
            <div style={{ display: 'flex', gap: 18, flexWrap: 'wrap' }}>
              {by.map(([h, n]) => <span key={h} className="num" style={{ display: 'inline-flex', alignItems: 'center', gap: 7, fontSize: 14 }}><StatusGlyph kind={HGLYPH[h]} />{byTxt[h](n)}</span>)}
            </div>
          </div>
        </section>

        <section className="card" style={{ overflow: 'hidden' }} aria-labelledby="riH">
          <div style={{ padding: '22px 18px 14px' }}>
            <H2 id="riH" pre="Risker i" strong="timmar" />
            <div className="lbl" style={{ marginTop: 5 }}>Timmar räknas mot kalkylen. Klicka på en risk för att se var den står.</div>
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: COLS, gap: 12, padding: '0 18px 8px', fontSize: 12.5, color: 'var(--ink-2)' }}>
            <span>Risk och källa</span><span style={{ textAlign: 'right' }}>Timmar</span><span>Hantering</span><span>Poster</span>
          </div>
          {sorted.map((r) => <RiskRow key={r.id} r={r} />)}
        </section>

        {b.terms.length > 0 && (
          <section className="card" style={{ overflow: 'hidden' }} aria-labelledby="afH">
            <div style={{ padding: '22px 18px 14px' }}>
              <H2 id="afH" pre="Villkor i" strong="AF" />
              <div className="lbl" style={{ marginTop: 5 }}>Citerade ordagrant ur de administrativa föreskrifterna.</div>
            </div>
            {b.terms.map((t) => <TermRow key={t.id} t={t} />)}
          </section>
        )}
      </div>
    </main>
  )
}
