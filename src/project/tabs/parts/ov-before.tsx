// Owner: U2. Översikt: "Innan du lämnar anbud" (questions, flags, top risks) and "Poster utan ritning".
import type { CSSProperties } from 'react'
import { useProject } from '../../context'
import type { CheckItem, Flag, FlagKind } from '../../../types/bundle'
import { fmtDate, fmtRel, plural } from '../../../lib/format'
import { StatusGlyph } from '../../../ui/StatusGlyph'
import { Arrow, Chev, H2, HANDLING, MiniChip, useGoTab } from './ov-shared'
import { riskRange } from './ri-range'

const FLAG_HEAD: Record<FlagKind, (n: number) => string> = {
  saknas: (n) => plural(n, 'handling saknas', 'handlingar saknas') + ' i underlaget',
  motstrid: (n) => plural(n, 'uppgift går', 'uppgifter går') + ' isär mellan dokumenten',
  notering: (n) => plural(n, 'notering', 'noteringar'),
}

const subHead: CSSProperties = { display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 12, padding: '18px 0 6px', fontSize: 14.5, fontWeight: 500 }
const rowBase: CSSProperties = { display: 'grid', alignItems: 'center', gap: 12, width: '100%', padding: '11px 8px', borderTop: '1px solid var(--div)', textAlign: 'left' }
const selStyle = (on: boolean): CSSProperties => (on ? { background: 'rgba(23,22,43,.045)', boxShadow: 'inset 2px 0 0 var(--ink)' } : {})

function Bang({ kind }: { kind: FlagKind }) {
  if (kind === 'notering') return <span style={{ display: 'flex', justifyContent: 'center' }}><StatusGlyph kind="ring" /></span>
  return <span style={{ width: 16, height: 16, borderRadius: '50%', boxShadow: 'inset 0 0 0 1.4px #D39484', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 10, color: 'var(--danger)' }}>!</span>
}

export function relDay(iso: string): string {
  const rel = fmtRel(iso)
  return rel === 'idag' || rel === 'imorgon' ? `${rel}, ${fmtDate(iso, false)}` : `${fmtDate(iso, false)}, ${rel}`
}

export function BeforeCard() {
  const { b, sel, select } = useProject()
  const go = useGoTab()
  const qd = b.meta.questionsDeadline
  const groups = (['motstrid', 'saknas', 'notering'] as FlagKind[]).map((k) => [k, b.flags.filter((f) => f.kind === k)] as const).filter(([, fs]) => fs.length)
  const risks = b.risks.slice(0, 4)
  const qNo = (qid?: string) => (qid ? b.questions.find((q) => q.id === qid)?.n : undefined)

  const flagRow = (f: Flag) => {
    const n = qNo(f.q)
    return (
      <div key={f.id} role="button" tabIndex={0} data-testid={`flag-${f.id}`} className="hov" onClick={() => select('f:' + f.id)} onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); select('f:' + f.id) } }}
        style={{ ...rowBase, gridTemplateColumns: '18px minmax(0,1fr) 72px 12px', cursor: 'pointer', ...selStyle(sel === 'f:' + f.id) }}>
        <Bang kind={f.kind} />
        <span style={{ minWidth: 0 }}>
          <span style={{ display: 'block', fontSize: 14, lineHeight: 1.35 }}>{f.title}</span>
          <span className="ell" style={{ display: 'block', fontSize: 12.5, color: 'var(--ink-2)', marginTop: 2 }}>{f.desc}</span>
        </span>
        <span style={{ display: 'flex', justifyContent: 'flex-end' }}>{n ? <MiniChip mono onClick={() => go('fragor', 'q:' + f.q)}>Fråga {n}</MiniChip> : null}</span>
        <Chev />
      </div>
    )
  }

  return (
    <section aria-labelledby="befH" className="card" style={{ padding: '26px 30px 18px' }}>
      <H2 id="befH" pre="Innan du lämnar" strong="anbud" />
      <div className="lbl" style={{ marginTop: 5 }}>Det som ska frågas eller förbehållas innan anbudet går iväg.</div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(220px,1fr))', gap: 12, marginTop: 16 }}>
        <button className="b hovp" onClick={() => go('fragor')} data-testid="ov-questions" style={{ display: 'flex', alignItems: 'center', gap: 14, padding: '14px 16px', borderRadius: 14, background: 'var(--soft)' }}>
          <span className="num" style={{ fontSize: 40, fontWeight: 200, letterSpacing: '-0.03em', lineHeight: 1 }}>{b.questions.length}</span>
          <span style={{ minWidth: 0 }}>
            <span style={{ display: 'block', fontSize: 14 }}>frågor till beställaren</span>
            {qd && <span style={{ display: 'block', fontVariantNumeric: 'tabular-nums', fontSize: 12.5, color: fmtRel(qd) === 'idag' ? 'var(--danger)' : 'var(--ink-2)', marginTop: 2 }}>Sista dag för frågor {relDay(qd)}</span>}
          </span>
          <span style={{ marginLeft: 'auto' }}><Arrow /></span>
        </button>
        <button className="b hovp" onClick={() => go('risker')} data-testid="ov-risks" style={{ display: 'flex', alignItems: 'center', gap: 14, padding: '14px 16px', borderRadius: 14, background: 'var(--soft)' }}>
          <span className="num" style={{ fontSize: 40, fontWeight: 200, letterSpacing: '-0.03em', lineHeight: 1 }}>{b.risks.length}</span>
          <span style={{ minWidth: 0 }}>
            <span style={{ display: 'block', fontSize: 14 }}>risker i timmar</span>
            <span style={{ display: 'block', fontSize: 12.5, color: 'var(--ink-2)', marginTop: 2, fontVariantNumeric: 'tabular-nums' }}>Anbudet ska vara inne {relDay(b.meta.deadline)}</span>
          </span>
          <span style={{ marginLeft: 'auto' }}><Arrow /></span>
        </button>
      </div>

      {groups.map(([k, fs]) => (
        <div key={k} id={`ov-flags-${k}`} style={{ scrollMarginTop: 16 }}>
          <div style={subHead}><span className="num">{FLAG_HEAD[k](fs.length)}</span></div>
          {fs.map(flagRow)}
        </div>
      ))}

      {risks.length > 0 && (
        <div>
          <div style={subHead}>
            <span>Största riskerna</span>
            <button className="b" onClick={() => go('risker')} style={{ fontSize: 13, fontWeight: 400, color: 'var(--ink-2)' }}>Alla {b.risks.length} risker <Arrow /></button>
          </div>
          {risks.map((r) => (
            <div key={r.id} role="button" tabIndex={0} data-testid={`risk-${r.id}`} className="hov" onClick={() => select('r:' + r.id)} onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); select('r:' + r.id) } }}
              style={{ ...rowBase, gridTemplateColumns: 'minmax(0,1fr) auto 96px 12px', cursor: 'pointer', ...selStyle(sel === 'r:' + r.id) }}>
              <span style={{ minWidth: 0 }}>
                <span style={{ display: 'block', fontSize: 14, lineHeight: 1.35 }}>{r.title}</span>
                <span className="ell" style={{ display: 'block', fontSize: 12.5, color: 'var(--ink-2)', marginTop: 2 }}>{r.desc}</span>
              </span>
              <span className="num" style={{ fontSize: 14, textAlign: 'right' }}>{riskRange(r.lo, r.hi)}</span>
              <span style={{ fontSize: 13, color: 'var(--ink-2)', textAlign: 'right' }}>{HANDLING[r.handling]}</span>
              <Chev />
            </div>
          ))}
        </div>
      )}
    </section>
  )
}

const STATE_TXT: Record<CheckItem['state'], string> = { med: 'Med i kalkylen', saknas: 'Saknas i kalkylen', ingarej: 'Ingår ej enligt underlaget', utanfor: 'Utanför timmar' }

export function ChecklistCard() {
  const { b, st, sel, select } = useProject()
  const go = useGoTab()
  if (!b.checklist.length) return null
  const stateOf = (c: CheckItem) => st.checklist[c.id] ?? c.state
  const counts = (['med', 'saknas', 'ingarej', 'utanfor'] as const).map((s) => [s, b.checklist.filter((c) => stateOf(c) === s).length] as const).filter(([, n]) => n)
  return (
    <section aria-labelledby="chkH" className="card" style={{ padding: '26px 30px 18px' }} data-testid="ov-checklist">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 12, flexWrap: 'wrap' }}>
        <H2 id="chkH" pre="Poster utan" strong="ritning" />
        <span className="num lbl">{counts.map(([s, n]) => `${n} ${STATE_TXT[s].toLowerCase()}`).join(' · ')}</span>
      </div>
      <div className="lbl" style={{ marginTop: 5, marginBottom: 12 }}>Det som inte syns på ritningen men ska med.</div>
      {b.checklist.map((c) => {
        const s = stateOf(c)
        const glyph = s === 'med' ? 'check' : s === 'saknas' ? 'x' : 'ring'
        return (
          <div key={c.id} role="button" tabIndex={0} data-testid={`chk-${c.id}`} className="hov" onClick={() => select('c:' + c.id)} onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); select('c:' + c.id) } }}
            style={{ ...rowBase, padding: '9px 8px', gridTemplateColumns: '14px minmax(0,1fr) auto', cursor: 'pointer', ...selStyle(sel === 'c:' + c.id) }}>
            <span style={{ display: 'flex', justifyContent: 'center' }}><StatusGlyph kind={glyph} /></span>
            <span style={{ minWidth: 0 }}>
              <span style={{ display: 'block', fontSize: 14, lineHeight: 1.35 }}>{c.label}</span>
              {c.note && <span className="ell" style={{ display: 'block', fontSize: 12.5, color: 'var(--ink-2)', marginTop: 1 }}>{c.note}</span>}
            </span>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, justifyContent: 'flex-end', fontSize: 13, color: s === 'saknas' ? 'var(--danger)' : 'var(--ink-2)', whiteSpace: 'nowrap' }}>
              {STATE_TXT[s]}
              {s === 'med' && (c.posts ?? []).slice(0, 3).map((nr) => <MiniChip key={nr} mono onClick={() => go('moment', 'p:' + nr)}>{nr}</MiniChip>)}
              {s === 'med' && (c.posts?.length ?? 0) > 3 && <span className="num">+{(c.posts?.length ?? 0) - 3}</span>}
            </span>
          </div>
        )
      })}
    </section>
  )
}

