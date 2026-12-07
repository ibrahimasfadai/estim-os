// Owner: U4. Kravkontroll (reference design tabKrav 817–869): requirements grouped by category with status.
import { useMemo, useState } from 'react'
import { useProject } from '../context'
import { FilterChip, MAIN, PostChip, RefLink, SEL_BG, rowKeys, uniqRefs } from './parts/an-ui'
import { KR_ST, KravGlyph, type KravStatus } from './parts/kr-status'

const CHIPS: ['all' | KravStatus, string][] = [['fraga', 'Utan post i kalkylen'], ['kalkyl', 'Kopplade'], ['ej', 'Annan entreprenad'], ['info', 'Utan kostnad'], ['all', 'Alla']]

export default function Krav() {
  const { b, sel, select, doc } = useProject()
  const short = (d: string) => doc(d)?.short ?? d
  const all = b.krav
  const [flt, setFlt] = useState<'all' | KravStatus>(() => (all.some((k) => k.status === 'fraga') ? 'fraga' : 'all'))
  const counts = useMemo(() => {
    const c: Record<KravStatus, number> = { kalkyl: 0, fraga: 0, info: 0, ej: 0 }
    for (const k of all) c[k.status]++
    return c
  }, [all])
  const list = flt === 'all' ? all : all.filter((k) => k.status === flt)

  const docs = new Set(all.flatMap((k) => k.refs.map((r) => r.d)))
  const oneDoc = docs.size === 1 ? b.docs.find((d) => d.id === [...docs][0]) : undefined

  return (
    <div style={MAIN}>
      <div className="card" style={{ padding: '18px 20px 20px', marginBottom: 16 }}>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px 24px', alignItems: 'baseline' }}>
          <span className="num" style={{ fontSize: 19, fontWeight: 500, letterSpacing: '-0.01em' }}>{all.length} {b.copy.kravTitle ?? (oneDoc ? `krav i ${oneDoc.short}` : 'krav i underlaget')}</span>
          <span className="num" style={{ fontSize: 13, color: 'var(--ink-2)' }}>{counts.kalkyl} kopplade</span>
        </div>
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

      {list.length === 0 && <div className="card" style={{ padding: '28px 22px', fontSize: 14, color: 'var(--ink-2)' }}>Inga krav i den här listan.</div>}

      {list.length > 0 && (
          <section className="card" style={{ overflow: 'hidden' }}>
            {list.map((k, i) => {
              const on = sel === 'k:' + k.id
              const st = KR_ST[k.status]
              return (
                <div key={k.id} data-testid={`krav-${k.id}`} {...rowKeys(() => select('k:' + k.id))} className="hov"
                  style={{ padding: '14px 20px 15px', borderTop: i ? '1px solid var(--row)' : undefined, cursor: 'pointer', ...(on ? SEL_BG : null) }}>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: '4px 10px', alignItems: 'center', fontSize: 13 }}>
                    {uniqRefs(k.refs, short).slice(0, 3).map((r, i) => <RefLink key={i} r={r} stop onClick={() => select('k:' + k.id, r)} />)}
                    <span style={{ marginLeft: 'auto', display: 'inline-flex', alignItems: 'center', gap: 7, fontSize: 13.5, color: 'var(--ink-2)', whiteSpace: 'nowrap' }}>
                      <KravGlyph s={k.status} />{st.label}
                    </span>
                  </div>
                  <div style={{ marginTop: 5, fontSize: 14.5, lineHeight: 1.55, color: 'var(--ink)' }}>{k.text}</div>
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
