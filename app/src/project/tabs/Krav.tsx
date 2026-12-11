// Owner: U4. Kravkontroll (reference design tabKrav 817–869): requirements grouped by category with status.
import { useMemo, useState } from 'react'
import { useProject } from '../context'
import { FilterChip, MAIN, PostChip, RefLink, SEL_BG, rowKeys, uniqRefs } from './parts/an-ui'
import { KR_ST, KravGlyph } from './parts/kr-status'
import { kravMotKalkyl } from './parts/kr-mot'
import { refLabel } from '../../lib/refs'
import { type KravKey, SET_ASIDE, kravKey } from '../../lib/truth'

const CHIPS: ['all' | KravKey, string][] = [['utan', 'Utan post i kalkylen'], ['fraga', 'Fråga till beställaren'], ['kalkyl', 'Kopplade'], ['ej', 'Annan entreprenad'], ['info', 'Utan kostnad'], ['all', 'Alla']]

export default function Krav() {
  const { b, calc, sel, select, doc } = useProject()
  const kmot = useMemo(() => kravMotKalkyl(b, calc), [b, calc])
  const short = (d: string) => doc(d)?.short ?? d
  const all = b.krav
  const [flt, setFlt] = useState<'all' | KravKey>(() => (all.some((k) => kravKey(k) === 'utan') ? 'utan' : 'all'))
  const counts = useMemo(() => {
    const c: Record<KravKey, number> = { kalkyl: 0, utan: 0, fraga: 0, info: 0, ej: 0 }
    for (const k of all) c[kravKey(k)]++
    return c
  }, [all])
  const list = flt === 'all' ? all : all.filter((k) => kravKey(k) === flt)

  const docs = new Set(all.flatMap((k) => k.refs.map((r) => r.d)))
  const oneDoc = docs.size === 1 ? b.docs.find((d) => d.id === [...docs][0]) : undefined

  return (
    <div style={MAIN}>
      {kmot.rows.length > 0 && (
        <section aria-labelledby="kmotH" className="card" data-testid="krav-mot" style={{ overflow: 'hidden', marginBottom: 14 }}>
          <div style={{ padding: '20px 22px 14px' }}>
            <h2 id="kmotH" style={{ margin: 0, fontSize: 20, fontWeight: 300, letterSpacing: '-0.01em', color: 'var(--ink)' }}>Leveranskrav mot <span style={{ fontWeight: 500 }}>kalkylen</span></h2>
            <div className="num" style={{ fontSize: 13, color: 'var(--ink-2)', marginTop: 5 }}>{kmot.sub} · <span style={{ color: 'var(--ink)' }}>{kmot.title}</span></div>
          </div>
          {kmot.rows.map((r, i) => (
            <div key={i} style={{ display: 'grid', gridTemplateColumns: 'minmax(0,1.5fr) minmax(170px,1fr) 108px', gap: '10px 20px', alignItems: 'start', padding: '14px 22px', borderTop: '1px solid var(--row)' }}>
              <span style={{ minWidth: 0 }}>
                <span style={{ display: 'flex', flexWrap: 'wrap', gap: '6px 10px', alignItems: 'center', fontSize: 12.5, color: 'var(--ink-2)' }}>
                  <span style={{ display: 'inline-flex', alignItems: 'center', height: 22, padding: '0 9px', borderRadius: 999, background: 'var(--chip)', color: 'var(--ink)' }}>{r.kind}</span>
                  {r.ref && <button className="b num" onClick={() => select('k:' + r.kravId, r.ref!)} style={{ color: 'var(--ink-2)', textDecoration: 'underline', textDecorationColor: 'rgba(23,22,43,.25)', textUnderlineOffset: 3 }}>{refLabel(r.ref, (d) => doc(d)?.short ?? d)}</button>}
                </span>
                <button className="b" onClick={() => select('k:' + r.kravId)} style={{ display: 'block', width: '100%', marginTop: 6, fontSize: 13.5, lineHeight: 1.5, color: 'var(--ink)', textAlign: 'left' }}>{r.krav}</button>
              </span>
              <span style={{ minWidth: 0, fontSize: 13, lineHeight: 1.5 }}>
                <button className="b" onClick={() => r.nr && select('p:' + r.nr)} style={{ display: 'flex', gap: 6, alignItems: 'baseline', color: 'var(--ink)', textAlign: 'left' }}>{r.nr && <span className="num" style={{ color: 'var(--ink-2)' }}>{r.nr}</span>}<span>{r.post}</span></button>
                <span className="num" style={{ display: 'block', color: 'var(--ink-2)', marginTop: 3 }}>Leveranskravet: {r.exp}</span>
                <span className="num" style={{ display: 'block', color: 'var(--ink-2)' }}>Kalkylen: <span style={{ color: 'var(--ink)' }}>{r.got}</span></span>
              </span>
              <span style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: 4, textAlign: 'right' }}>
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 12.5, whiteSpace: 'nowrap', color: r.ok ? 'var(--B-fg)' : '#A35F50' }}><span style={{ width: 9, height: 9, borderRadius: '50%', background: r.ok ? '#5E8A70' : '#D39484' }} />{r.ok ? 'Stämmer' : 'Avviker'}</span>
                <span style={{ fontSize: 12, color: 'var(--ink-2)', lineHeight: 1.4 }}>{r.msg}</span>
              </span>
            </div>
          ))}
          {counts.utan > 0 && (
            <button className="b hov" onClick={() => setFlt('utan')} style={{ display: 'flex', alignItems: 'center', gap: 10, width: '100%', padding: '13px 22px', borderTop: '1px solid var(--row)', fontSize: 13, color: 'var(--ink)', textAlign: 'left' }}>
              <span style={{ width: 16, height: 16, borderRadius: '50%', boxShadow: 'inset 0 0 0 1.4px #D39484', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 10, color: '#A35F50', flex: 'none' }}>!</span>
              <span className="num">{counts.utan} leveranskrav saknar egen post och kan påverka priset</span>
              <span style={{ color: 'var(--arrow)', marginLeft: 'auto' }}>Visa →</span>
            </button>
          )}
        </section>
      )}
      <div className="card" style={{ padding: '18px 20px 20px', marginBottom: 16 }}>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px 24px', alignItems: 'baseline' }}>
          <span className="num" style={{ fontSize: 19, fontWeight: 500, letterSpacing: '-0.01em' }}>{all.length} {b.copy.kravTitle ?? (oneDoc ? `leveranskrav i ${oneDoc.short}` : 'leveranskrav i underlaget')}</span>
          <span className="num" style={{ fontSize: 13, color: 'var(--ink-2)' }}>{counts.kalkyl} kopplade</span>
        </div>
        {b.kravNotRead && b.kravNotRead.length > 0 && (
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginTop: 10, fontSize: 13.5, color: 'var(--ink)' }}>
            <span aria-hidden style={{ display: 'inline-block', width: 9, height: 9, flex: 'none', background: 'linear-gradient(45deg,transparent 41%,#B9705F 41%,#B9705F 59%,transparent 59%),linear-gradient(-45deg,transparent 41%,#B9705F 41%,#B9705F 59%,transparent 59%)' }} />
            <span>Inte genomgångna för leveranskrav: {b.kravNotRead.join(', ')}</span>
          </div>
        )}
        {all.length > 0 && (
          <div style={{ height: 4, borderRadius: 999, background: 'rgba(0,0,0,.06)', overflow: 'hidden', marginTop: 16 }}>
            <div style={{ height: '100%', width: `${Math.round((counts.kalkyl / all.length) * 100)}%`, background: 'rgba(23,22,43,.62)', borderRadius: 999 }} />
          </div>
        )}
      </div>

      <div style={{ display: 'flex', gap: 6, marginBottom: 14, flexWrap: 'wrap' }}>
        {CHIPS.filter(([k]) => k === 'all' || counts[k] > 0).map(([k, label]) => (
          <FilterChip key={k} on={flt === k} label={label} n={k === 'all' ? all.length : counts[k]} onClick={() => setFlt(k)} testId={`krav-flt-${k}`} />
        ))}
      </div>

      {list.length === 0 && <div className="card" style={{ padding: '28px 22px', fontSize: 14, color: 'var(--ink-2)' }}>Inga leveranskrav i den här listan.</div>}

      {list.length > 0 && (
          <section className="card" style={{ overflow: 'hidden' }}>
            {list.map((k, i) => {
              const on = sel === 'k:' + k.id
              const kk = kravKey(k)
              const st = KR_ST[kk]
              return (
                <div key={k.id} data-testid={`krav-${k.id}`} {...rowKeys(() => select('k:' + k.id))} className="hov"
                  style={{ padding: '14px 20px 15px', borderTop: i ? '1px solid var(--row)' : undefined, cursor: 'pointer', ...(on ? SEL_BG : null) }}>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: '4px 10px', alignItems: 'center', fontSize: 13 }}>
                    {uniqRefs(k.refs, short).slice(0, 3).map((r, i) => <RefLink key={i} r={r} stop onClick={() => select('k:' + k.id, r)} />)}
                    <span style={{ marginLeft: 'auto', display: 'inline-flex', alignItems: 'center', gap: 7, fontSize: 13.5, color: 'var(--ink-2)', whiteSpace: 'nowrap' }}>
                      <KravGlyph s={kk} />{k.why ? SET_ASIDE : st.label}
                    </span>
                  </div>
                  <div style={{ marginTop: 5, fontSize: 14.5, lineHeight: 1.55, color: 'var(--ink)' }}>{k.text}</div>
                  {k.why && <div data-testid={`krav-why-${k.id}`} style={{ marginTop: 4, fontSize: 13, lineHeight: 1.5, color: 'var(--ink-2)' }}>{k.why}</div>}
                  {k.posts && k.posts.length > 0 && (
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 9, alignItems: 'center' }}>
                      <span style={{ fontSize: 13, color: 'var(--ink-2)', marginRight: 2 }}>Finns i</span>
                      {k.posts.slice(0, 6).map((nr) => {
                        const p = b.posts.find((x) => x.nr === nr)
                        return <PostChip key={nr} nr={nr} stop label={p ? `${p.nr} ${p.name}` : nr} />
                      })}
                      {k.posts.length > 6 && <span className="num" style={{ fontSize: 13, color: 'var(--ink-2)' }}>+{k.posts.length - 6}</span>}
                    </div>
                  )}
                </div>
              )
            })}
          </section>
      )}
    </div>
  )
}
