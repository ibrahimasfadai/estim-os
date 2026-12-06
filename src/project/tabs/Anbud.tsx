// Owner: U4. Anbud (reference design tabAnb 1012–1093, design-spec §4): the client's form, filled from the calc.
// Hours come from the calc; every price is typed by the estimator. Nothing here computes kronor.
import { useLayoutEffect, useRef, useState } from 'react'
import type { AnbudField, AnbudSection, Ref } from '../../types/bundle'
import { useStore } from '../../state/store'
import { fmtDate, fmtH } from '../../lib/format'
import { refLabel } from '../../lib/refs'
import { liveHours } from '../../export/model'
import { useProject } from '../context'
import { MAIN } from './parts/an-ui'
import { AnInput } from './parts/an-input'
import { ExportMenu } from './parts/an-export'
import { AnChecks } from './parts/an-checks'

const GRID = (hours: boolean) => `minmax(0,1fr) ${hours ? '86px ' : ''}228px`

function SrcChip({ r, onClick }: { r: Ref; onClick: () => void }) {
  const { doc } = useProject()
  return (
    <button type="button" className="b num" onClick={onClick} title="Visa i underlaget"
      style={{ display: 'inline-flex', alignItems: 'center', height: 24, fontSize: 12.5, color: 'var(--ink-2)', background: 'var(--chip)', border: '1px solid rgba(79,75,71,.22)', borderRadius: 999, padding: '0 10px', whiteSpace: 'nowrap' }}>
      {refLabel(r, (d) => doc(d)?.short ?? d)}
    </button>
  )
}

function FieldRow({ f, sec, showHours }: { f: AnbudField; sec: AnbudSection; showHours: boolean }) {
  const { id, b, calc, st, select } = useProject()
  const patch = useStore((s) => s.patch)
  const h = liveHours(b, calc, f)
  const set = (v: string) => patch(id, (s) => { if (v) s.anbud[f.id] = v; else delete s.anbud[f.id] })
  return (
    <div style={{ display: 'grid', gridTemplateColumns: GRID(showHours), gap: 14, alignItems: 'center', padding: '10px 0', borderBottom: '1px solid var(--row)' }}>
      <label htmlFor={f.kind === 'readonly' ? undefined : `anb-${f.id}`} style={{ minWidth: 0 }}>
        <span style={{ display: 'block', fontSize: 14.5, color: 'var(--ink)', lineHeight: 1.4 }}>{f.label}</span>
        {f.help && <span style={{ display: 'block', fontSize: 13, color: 'var(--ink-2)', marginTop: 2, lineHeight: 1.45 }}>{f.help}</span>}
      </label>
      {showHours && <span className="num" data-testid={`anbud-hours-${f.id}`} style={{ textAlign: 'right', fontSize: 14, color: h != null ? 'var(--ink-2)' : 'transparent' }}>{h != null ? `${fmtH(h)} h` : ''}</span>}
      {f.kind === 'readonly' ? (
        <span data-testid={`anbud-field-${f.id}`} style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', justifyContent: 'space-between', minHeight: 40 }}>
          <span className={/^[\d−-]/.test(f.value ?? '') ? 'num' : undefined} style={{ fontSize: 15, fontWeight: 500, color: 'var(--ink)', lineHeight: 1.4, minWidth: 0 }}>{f.value}{f.unit && /^[\d−-]/.test(f.value ?? '') ? ` ${f.unit}` : ''}</span>
          {f.src && <SrcChip r={f.src} onClick={() => select('anb:' + sec.id, f.src)} />}
        </span>
      ) : (
        <AnInput f={f} value={st.anbud[f.id] ?? ''} onChange={set} />
      )}
    </div>
  )
}

function Section({ s, nr }: { s: AnbudSection; nr: number }) {
  const { b, calc, select } = useProject()
  const fields = s.fields ?? []
  const showHours = fields.some((f) => liveHours(b, calc, f) != null)
  return (
    <section id={`anb-sec-${s.id}`} data-testid={`anbud-sec-${s.id}`} style={{ marginTop: 34, scrollMarginTop: 24 }}>
      <h2 style={{ margin: '0 0 8px', fontSize: 16.5, fontWeight: 500, color: 'var(--ink)' }}>{nr} · {s.title}</h2>
      {s.intro && <p style={{ margin: '0 0 8px', fontSize: 14, color: 'var(--ink-2)', lineHeight: 1.55 }}>{s.intro}</p>}
      {fields.length > 0 && (
        <div style={{ borderTop: '1px solid rgba(0,0,0,.12)' }}>
          {showHours && (
            <div style={{ display: 'grid', gridTemplateColumns: GRID(true), gap: 14, padding: '7px 0 0', fontSize: 12.5, color: 'var(--ink-2)' }}>
              <span /><span style={{ textAlign: 'right' }}>Timmar</span><span />
            </div>
          )}
          {fields.map((f) => <FieldRow key={f.id} f={f} sec={s} showHours={showHours} />)}
        </div>
      )}
      {s.lines && s.lines.length > 0 && (
        <ul style={{ margin: fields.length ? '12px 0 0' : 0, paddingLeft: 20, fontSize: 14.5, lineHeight: 1.6 }}>
          {s.lines.map((l, i) => <li key={i} style={{ margin: '4px 0' }}>{l}</li>)}
        </ul>
      )}
      {s.quote && (
        <figure style={{ margin: '12px 0 0', padding: '12px 16px 12px 18px', background: 'var(--soft)', borderLeft: '2px solid #B4CBBC', borderRadius: '0 10px 10px 0' }}>
          <blockquote style={{ margin: 0, fontSize: 14.5, lineHeight: 1.55, color: 'var(--ink)' }}>”{s.quote.text}”</blockquote>
          <figcaption style={{ marginTop: 8, display: 'flex', alignItems: 'center', gap: 8, fontSize: 13, color: 'var(--ink-2)' }}>
            Citat ur <SrcChip r={s.quote.ref} onClick={() => select('anb:' + s.id, s.quote!.ref)} />
          </figcaption>
        </figure>
      )}
    </section>
  )
}

export default function Anbud() {
  const { b, calc } = useProject()
  const a = b.anbud
  const m = b.meta
  const meta: [string, string][] = [
    ['Till', a.recipient],
    ['Projekt', m.name],
    ['Entreprenad', m.contract],
    ['Sista anbudsdag', fmtDate(m.deadline)],
  ]
  const sub = b.copy.anbSub ?? [m.kind, m.place].filter(Boolean).join(' · ')
  const wrap = useRef<HTMLDivElement>(null)
  const [wide, setWide] = useState(true)
  useLayoutEffect(() => {
    const el = wrap.current
    if (!el) return
    const ro = new ResizeObserver(([e]) => setWide(e.contentRect.width >= 980))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])
  const internt = (
    <section className="card" style={{ padding: '14px 18px' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10 }}>
        <span style={{ fontSize: 15, fontWeight: 500 }}>Internt</span>
        <span style={{ fontSize: 12.5, color: 'var(--ink-2)', boxShadow: 'inset 0 0 0 1px rgba(0,0,0,.1)', borderRadius: 6, padding: '1px 8px' }}>Följer inte med i anbudet</span>
      </div>
      <div className="num" style={{ fontSize: 14, lineHeight: 1.55, marginTop: 8, color: 'var(--ink)', whiteSpace: 'normal' }}>
        Kalkylen: {fmtH(calc.total)} h. {calc.mont} montörer ≈ {calc.weeks} {calc.weeks === 1 ? 'vecka' : 'veckor'}.
        {calc.outside > 0 && <> Utanför totalen: {fmtH(calc.outside)} h.</>}
      </div>
    </section>
  )
  const doc = (
        <div style={{ flex: '1 1 0', minWidth: 0, backgroundColor: 'rgba(0,0,0,.05)', backgroundImage: 'radial-gradient(#DCDCE2 1px,transparent 1px)', backgroundSize: '14px 14px', borderRadius: 16, padding: '28px 20px' }}>
          <article aria-label={a.title} data-testid="anbud-doc" style={{ maxWidth: 780, margin: '0 auto', background: '#fff', borderRadius: 6, boxShadow: '0 1px 2px rgba(16,24,40,.08),0 14px 36px rgba(16,24,40,.10)', padding: '44px 48px 48px', fontSize: 14.5, lineHeight: 1.6, color: '#27272A' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 16, paddingBottom: 20, borderBottom: '1px solid var(--head)' }}>
              <div style={{ fontSize: 12.5, letterSpacing: '.04em', color: 'var(--ink-2)' }}>{a.title.toUpperCase()} · {m.name.toUpperCase()}</div>
              <div className="num" style={{ fontSize: 12.5, color: 'var(--ink-2)', whiteSpace: 'nowrap' }}>{fmtDate(new Date().toISOString().slice(0, 10))}</div>
            </div>
            <h1 style={{ margin: '24px 0 4px', fontSize: 27, fontWeight: 500, letterSpacing: '-0.02em', color: 'var(--ink)', lineHeight: 1.2 }}>{a.docTitle}</h1>
            {sub && <div style={{ fontSize: 14.5, color: 'var(--ink-2)' }}>{sub}</div>}
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2,minmax(0,1fr))', gap: '12px 28px', marginTop: 20, fontSize: 14 }}>
              {meta.filter(([, v]) => v).map(([l, v]) => (
                <div key={l}><div style={{ fontSize: 12.5, color: 'var(--ink-2)' }}>{l}</div><div style={{ color: 'var(--ink)', fontWeight: 500, marginTop: 1 }}>{v}</div></div>
              ))}
            </div>
            {a.sections.map((s, i) => <Section key={s.id} s={s} nr={i + 1} />)}
          </article>
        </div>
  )
  return (
    <div style={MAIN}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 16, marginBottom: 16, flexWrap: 'wrap' }}>
        <div style={{ minWidth: 0 }}>
          <h2 data-testid="anbud-title" style={{ margin: 0, fontSize: 24, fontWeight: 300, letterSpacing: '-0.01em' }}>{a.title}</h2>
          <div style={{ fontSize: 14, color: 'var(--ink-2)', marginTop: 2 }}>Timmarna kommer från kalkylen. Priserna fyller du i.</div>
        </div>
        <ExportMenu />
      </div>
      {a.sections.length > 3 && (
        <nav aria-label="Avsnitt" style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 14 }}>
          {a.sections.map((s, i) => (
            <button key={s.id} type="button" className="b" data-testid={`anbud-nav-${s.id}`}
              onClick={() => document.getElementById(`anb-sec-${s.id}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' })}
              style={{ display: 'inline-flex', alignItems: 'center', gap: 7, height: 32, padding: '0 12px', borderRadius: 999, background: 'var(--chip)', fontSize: 13.5, color: 'var(--ink)', whiteSpace: 'nowrap' }}>
              <span className="num" style={{ color: 'var(--ink-2)' }}>{i + 1}</span>{s.title}
            </button>
          ))}
        </nav>
      )}
      <div ref={wrap} style={{ display: 'flex', gap: 20, alignItems: 'flex-start', flexDirection: wide ? 'row' : 'column' }}>
        {wide ? (
          <>
            {doc}
            <aside style={{ flex: '0 0 300px', minWidth: 0, display: 'flex', flexDirection: 'column', gap: 14, position: 'sticky', top: 16 }}>
              <AnChecks />
              {internt}
            </aside>
          </>
        ) : (
          <>
            <div style={{ width: '100%', display: 'flex', flexDirection: 'column', gap: 12 }}>
              <AnChecks compact />
            </div>
            <div style={{ width: '100%', display: 'flex' }}>{doc}</div>
            <div style={{ width: '100%' }}>{internt}</div>
          </>
        )}
      </div>
    </div>
  )
}
