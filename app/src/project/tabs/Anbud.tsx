// Owner: U4. Anbud: the questions to ask the client and the reservations to write into the offer, each with its
// source and ready to copy. With a tender form in the result, the form follows (reference design tabAnb 1012–1093):
// every price is typed by the estimator, nothing here computes kronor.
import type { AnbudField, AnbudSection, Ref } from '../../types/bundle'
import { useStore } from '../../state/store'
import { refLabel } from '../../lib/refs'
import { anbudLists, formQuestions } from '../../lib/truth'
import { useProject } from '../context'
import { MAIN } from './parts/an-ui'
import { AnInput } from './parts/an-input'
import { AnList } from './parts/an-lists'

function SrcChip({ r, label, onClick }: { r: Ref; label?: string; onClick: () => void }) {
  const { doc } = useProject()
  return (
    <button type="button" className="b num" onClick={onClick} title="Visa i underlaget"
      style={{ display: 'inline-flex', alignItems: 'center', height: 24, fontSize: 12.5, color: 'var(--ink-2)', background: 'var(--chip)', border: '1px solid rgba(79,75,71,.22)', borderRadius: 999, padding: '0 10px', whiteSpace: 'nowrap' }}>
      {label && (label + ' · ')}{refLabel(r, (d) => doc(d)?.short ?? d)}
    </button>
  )
}

/** A field: its label with where the form prints it, then the value the tender gives with its source, or the
 * estimator's input. */
function FieldRow({ f }: { f: AnbudField }) {
  const { id, st, select } = useProject()
  const patch = useStore((s) => s.patch)
  const set = (v: string) => patch(id, (s) => { if (v) s.anbud[f.id] = v; else delete s.anbud[f.id] })
  return (
    <div data-testid={`anbud-row-${f.id}`} style={{ display: 'grid', gridTemplateColumns: 'minmax(0,1fr) 228px', gap: 14, alignItems: 'center', padding: '10px 0', borderBottom: '1px solid var(--row)' }}>
      <div style={{ minWidth: 0 }}>
        <label htmlFor={f.kind === 'readonly' ? undefined : `anb-${f.id}`} style={{ display: 'block', fontSize: 14.5, color: 'var(--ink)', lineHeight: 1.4 }}>{f.label}</label>
        {(f.src || f.columnSrc) && (
          <span style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap', marginTop: 6 }}>
            {f.src && <SrcChip r={f.src} label={f.columnSrc ? 'Rad' : undefined} onClick={() => select('anbf:' + f.id, f.src)} />}
            {f.columnSrc && <SrcChip r={f.columnSrc} label="Kolumn" onClick={() => select('anbf:' + f.id, f.columnSrc)} />}
          </span>
        )}
      </div>
      {f.kind === 'readonly' ? (
        <span data-testid={`anbud-field-${f.id}`} style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', justifyContent: 'space-between', minHeight: 40 }}>
          <span className={/^[\d−-]/.test(f.value ?? '') ? 'num' : undefined} style={{ fontSize: 15, fontWeight: 500, color: 'var(--ink)', lineHeight: 1.4, minWidth: 0 }}>{f.value}{f.unit && /^[\d−-]/.test(f.value ?? '') ? ` ${f.unit}` : ''}</span>
          {f.valueSrc && <SrcChip r={f.valueSrc} onClick={() => select('anbf:' + f.id, f.valueSrc)} />}
        </span>
      ) : (
        <AnInput f={f} value={st.anbud[f.id] ?? ''} onChange={set} />
      )}
    </div>
  )
}

function Section({ s, nr }: { s: AnbudSection; nr: number }) {
  const fields = s.fields ?? []
  return (
    <section id={`anb-sec-${s.id}`} data-testid={`anbud-sec-${s.id}`} style={{ marginTop: 34, scrollMarginTop: 24 }}>
      <h2 style={{ margin: '0 0 8px', fontSize: 16.5, fontWeight: 500, color: 'var(--ink)' }}>{nr} · {s.title}</h2>
      {fields.length > 0 && (
        <div style={{ borderTop: '1px solid rgba(0,0,0,.12)' }}>
          {fields.map((f) => <FieldRow key={f.id} f={f} />)}
        </div>
      )}
    </section>
  )
}

export default function Anbud() {
  const { b, review } = useProject()
  if (review) return <Unpriced />
  const lists = anbudLists(b)
  return (
    <div style={MAIN}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
        <AnList id="fragor" title="Frågor till beställaren" items={lists.fragor} sub="Det som saknas eller går isär i underlaget." />
        <AnList id="forbehall" title="Förbehåll i anbudet" items={lists.forbehall} sub="Noteringar ur läsningen, att skriva in i anbudet." />
        <AnList id="internal" title="Kryssrutor att granska" items={formQuestions(b.flags)} />
      </div>
      {b.anbud.sections.length > 0 && <Form />}
    </div>
  )
}

/** A private reading has no prices, so its offer cannot be made (reference design §14, prices off): the card alone,
 * without its button, since no price can be set on one. Its questions and notes are on Frågor och risker. */
function Unpriced() {
  return (
    <div style={MAIN}>
      <div className="card" data-testid="anbud-unpriced" style={{ padding: '22px 30px' }}>
        <span style={{ fontSize: 15, fontWeight: 500, color: 'var(--ink)' }}>Lägg på era priser innan anbudet kan skapas.</span>
      </div>
    </div>
  )
}

/** The client's form, when the result has one. */
function Form() {
  const { b } = useProject()
  const a = b.anbud
  return (
    <div style={{ marginTop: 28 }}>
      {a.sections.length > 3 && (
        <nav aria-label="Avsnitt" style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center', marginBottom: 14 }}>
          {a.sections.map((s, i) => (
            <button key={s.id} type="button" className="b" data-testid={`anbud-nav-${s.id}`}
              onClick={() => document.getElementById(`anb-sec-${s.id}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' })}
              style={{ display: 'inline-flex', alignItems: 'center', gap: 7, height: 32, padding: '0 12px', borderRadius: 999, background: 'var(--chip)', fontSize: 13.5, color: 'var(--ink)', whiteSpace: 'nowrap' }}>
              <span className="num" style={{ color: 'var(--ink-2)' }}>{i + 1}</span>{s.title}
            </button>
          ))}
        </nav>
      )}
      <div style={{ backgroundColor: 'rgba(0,0,0,.05)', backgroundImage: 'radial-gradient(#DCDCE2 1px,transparent 1px)', backgroundSize: '14px 14px', borderRadius: 16, padding: '28px 20px' }}>
        <article aria-label={a.title} data-testid="anbud-doc" style={{ maxWidth: 780, margin: '0 auto', background: '#fff', borderRadius: 6, boxShadow: '0 1px 2px rgba(16,24,40,.08),0 14px 36px rgba(16,24,40,.10)', padding: '44px 48px 48px', fontSize: 14.5, lineHeight: 1.6, color: '#27272A' }}>
          <div style={{ paddingBottom: 20, borderBottom: '1px solid var(--head)', fontSize: 12.5, letterSpacing: '.04em', color: 'var(--ink-2)' }}>ANBUD {b.meta.name.toUpperCase()}</div>
          <h1 style={{ margin: '24px 0 4px', fontSize: 27, fontWeight: 500, letterSpacing: '-0.02em', color: 'var(--ink)', lineHeight: 1.2 }}>{a.docTitle}</h1>
          {a.sections.map((s, i) => <Section key={s.id} s={s} nr={i + 1} />)}
        </article>
      </div>
    </div>
  )
}
