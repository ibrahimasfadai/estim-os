// Owner: U4. Kravkontroll (reference design tabKrav 817–869): requirements grouped by category with status.
import { useMemo, useState } from 'react'
import type { Krav as KravT } from '../../types/bundle'
import { useProject } from '../context'
import { CardHead, FilterChip, MAIN, PostChip, RefLink, SEL_BG, rowKeys, uniqRefs } from './parts/an-ui'
import { KR_ST, KravGlyph, type KravStatus } from './parts/kr-status'

const ORDER: KravStatus[] = ['kalkyl', 'fraga', 'ej', 'info']

export default function Krav() {
  const { b, sel, select, doc } = useProject()
  const short = (d: string) => doc(d)?.short ?? d
  const [flt, setFlt] = useState<'all' | KravStatus>('all')
  const all = b.krav
  const counts = useMemo(() => {
    const c: Record<KravStatus, number> = { kalkyl: 0, fraga: 0, info: 0, ej: 0 }
    for (const k of all) c[k.status]++
    return c
  }, [all])
  const groups = useMemo(() => {
    const m = new Map<string, KravT[]>()
    for (const k of all) {
      if (flt !== 'all' && k.status !== flt) continue
      if (!m.has(k.cat)) m.set(k.cat, [])
      m.get(k.cat)!.push(k)
    }
    return [...m.entries()]
  }, [all, flt])

  const docs = new Set(all.flatMap((k) => k.refs.map((r) => r.d)))
  const oneDoc = docs.size === 1 ? b.docs.find((d) => d.id === [...docs][0]) : undefined

  return (
    <div style={MAIN}>
      <div className="card" style={{ padding: '20px 22px 18px', marginBottom: 14 }}>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px 28px', alignItems: 'baseline' }}>
          <span className="num" style={{ fontSize: 21, fontWeight: 500 }}>{all.length} {b.copy.kravTitle ?? (oneDoc ? `krav i ${oneDoc.short}` : 'krav i underlaget')}</span>
          <span className="num" style={{ fontSize: 14, color: 'var(--ink-2)' }}>{counts.kalkyl} finns i kalkylen</span>
        </div>
        {b.copy.kravIntro && <div style={{ marginTop: 8, fontSize: 14, color: 'var(--ink-2)', lineHeight: 1.5, maxWidth: 680 }}>{b.copy.kravIntro}</div>}
        {all.length > 0 && (
          <>
            <div style={{ display: 'flex', height: 5, borderRadius: 999, overflow: 'hidden', gap: 2, margin: '16px 0 12px' }}>
              {ORDER.filter((k) => counts[k] > 0).map((k) => <span key={k} style={{ flex: counts[k], background: KR_ST[k].bar }} />)}
            </div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px 22px', fontSize: 13.5, color: 'var(--ink-2)' }}>
              {ORDER.filter((k) => counts[k] > 0).map((k) => (
                <button key={k} type="button" className="b" onClick={() => setFlt(flt === k ? 'all' : k)} style={{ display: 'inline-flex', alignItems: 'center', gap: 8, color: 'var(--ink-2)' }}>
                  <span style={{ width: 8, height: 8, borderRadius: 2, background: KR_ST[k].bar }} />
                  <span className="num" style={{ color: 'var(--ink)' }}>{counts[k]}</span>{KR_ST[k].hint}
                </button>
              ))}
            </div>
          </>
        )}
      </div>

      <div style={{ display: 'flex', gap: 6, marginBottom: 14, flexWrap: 'wrap' }}>
        <FilterChip on={flt === 'all'} label="Alla" n={all.length} onClick={() => setFlt('all')} testId="krav-flt-all" />
        {ORDER.map((k) => <FilterChip key={k} on={flt === k} label={KR_ST[k].label} n={counts[k]} onClick={() => setFlt(k)} testId={`krav-flt-${k}`} />)}
      </div>

      {groups.length === 0 && <div className="card" style={{ padding: '28px 22px', fontSize: 14, color: 'var(--ink-2)' }}>Inga krav i den här listan.</div>}

      <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
        {groups.map(([cat, ks]) => (
          <section key={cat} className="card" style={{ overflow: 'hidden' }}>
            <CardHead title={cat} count={ks.length} />
            {ks.map((k) => {
              const on = sel === 'k:' + k.id
              const st = KR_ST[k.status]
              return (
                <div key={k.id} data-testid={`krav-${k.id}`} {...rowKeys(() => select('k:' + k.id))} className="hov"
                  style={{ padding: '14px 22px 15px', borderTop: '1px solid var(--row)', cursor: 'pointer', ...(on ? SEL_BG : null) }}>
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
        ))}
      </div>
    </div>
  )
}
