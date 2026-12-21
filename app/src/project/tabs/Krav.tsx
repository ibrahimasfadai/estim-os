// Owner: U4. Leveranskrav (reference design tabKrav 817–869): the requirement list, rows of work and material apart
// from the rows judged by themselves, each with its sources, the posts that take it and the estimator's sign-off. The
// open row shows its posts in full (parts/kr-row.tsx) and the Källpanel shows its quote, so the list stays in view.
import { useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { useProject } from '../context'
import { showPanel } from '../../state/store'
import { asksOf, frLists } from './Fragor'
import { CHIP, FilterChip, MAIN, PostChip, RefLink, SEL_BG, rowKeys, uniqRefs } from './parts/an-ui'
import { KR_ST, KravGlyph } from './parts/kr-status'
import { kravMotKalkyl } from './parts/kr-mot'
import { KravDetail } from './parts/kr-row'
import { ONLY_REVIEW } from './parts/ov-shared'
import { refLabel } from '../../lib/refs'
import { plural } from '../../lib/format'
import { INFO_LABEL, KRAV_LIST_NOTE, type KravKey, SET_ASIDE, kindLabel, kravKey, needsLine, reviewReason, signCount, signText } from '../../lib/truth'
import type { Krav as KravRow } from '../../types/bundle'
import type { Signoff } from '../../state/store'
import { StatusGlyph } from '../../ui/StatusGlyph'

type Filter = 'all' | 'osign' | 'fel' | KravKey
const CHIPS: [Filter, string][] = [['osign', 'Inte signerade'], ['fel', 'Stämmer inte'], ['utan', 'Utan post i kalkylen'], ['fraga', 'Fråga till beställaren'], ['kalkyl', 'Kopplade'], ['ej', 'Annan entreprenad'], ['info', INFO_LABEL], ['all', 'Alla']]
const GROUPS = [
  { line: true, id: 'line', title: 'Arbete och material', sub: 'En post i kalkylen ska ta varje rad.' },
  { line: false, id: 'own', title: 'Villkor och annat', sub: 'Bedöms var för sig. Ingen post behöver ta raden.' },
]
const matches = (f: Filter, k: KravRow, v: Signoff | undefined) => (f === 'all' ? true : f === 'osign' ? !v : f === 'fel' ? v?.ok === false : kravKey(k) === f)

export default function Krav() {
  const { id, b, calc, st, sel, select, doc, edits, review: reading } = useProject()
  const kmot = useMemo(() => kravMotKalkyl(b, calc), [b, calc])
  // Frågor och risker is open on a private reading alone (app/nav.ts)
  const asks = useMemo(() => (reading ? frLists(b, calc) : null), [b, calc, reading])
  const short = (d: string) => doc(d)?.short ?? d
  const all = b.krav
  const signoff = st.signoff ?? {}
  const [flt, setFilter] = useState<Filter>(() => (all.some((k) => kravKey(k) === 'utan') ? 'utan' : 'all'))
  const [params, setParams] = useSearchParams()
  const review = b.qualityReview
  const reviewing = !!review && params.get(ONLY_REVIEW[0]) === ONLY_REVIEW[1]
  const setFlt = (f: Filter | 'review') => {
    if (f !== 'review') setFilter(f)
    if (reviewing || f === 'review') {
      const next = new URLSearchParams(params)
      if (f === 'review') next.set(...ONLY_REVIEW)
      else next.delete(ONLY_REVIEW[0])
      setParams(next, { replace: true })
    }
  }
  const counts = Object.fromEntries(CHIPS.map(([f]) => [f, all.filter((k) => matches(f, k, signoff[k.id])).length])) as Record<Filter, number>
  const sign = signCount(all, signoff)
  const list = all.filter((k) => reviewing ? !!reviewReason(review, k) : matches(flt, k, signoff[k.id]))

  const docs = new Set(all.flatMap((k) => k.refs.map((r) => r.d)))
  const oneDoc = docs.size === 1 ? b.docs.find((d) => d.id === [...docs][0]) : undefined
  const title = b.copy.kravTitle ? `${all.length} ${b.copy.kravTitle}` : `${plural(all.length, 'rad', 'rader')} i listan${oneDoc ? ` ur ${oneDoc.short}` : ''}`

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
      <div className="card" data-testid="krav-head" style={{ padding: '18px 20px 18px', marginBottom: 16 }}>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px 24px', alignItems: 'baseline' }}>
          <span className="num" style={{ fontSize: 19, fontWeight: 500, letterSpacing: '-0.01em' }}>{title}</span>
          <span className="num" style={{ fontSize: 13, color: 'var(--ink-2)' }}>{counts.kalkyl} kopplade</span>
          {edits === 'all' && <span className="num" data-testid="krav-signed" style={{ fontSize: 14, color: 'var(--ink)' }}>{signText(sign)}</span>}
        </div>
        <p data-testid="krav-note" style={{ margin: '8px 0 0', maxWidth: 720, fontSize: 13, lineHeight: 1.5, color: 'var(--ink-2)' }}>{KRAV_LIST_NOTE}</p>
        {reviewing && <p style={{ margin: '8px 0 0', fontSize: 13.5 }}>Kontrollbehov vid läsningen. Även kopplade krav kan sakna mängd eller inköp. Signering och egna ändringar påverkar inte urvalet.</p>}
        {b.kravNotRead && b.kravNotRead.length > 0 && (
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginTop: 10, fontSize: 13.5, color: 'var(--ink)' }}>
            <span aria-hidden style={{ display: 'inline-block', width: 9, height: 9, flex: 'none', background: 'linear-gradient(45deg,transparent 41%,#B9705F 41%,#B9705F 59%,transparent 59%),linear-gradient(-45deg,transparent 41%,#B9705F 41%,#B9705F 59%,transparent 59%)' }} />
            <span>Inte genomgångna för leveranskrav: {b.kravNotRead.join(', ')}</span>
          </div>
        )}
      </div>

      <div style={{ display: 'flex', gap: 6, marginBottom: 14, flexWrap: 'wrap' }}>
        {review && <FilterChip on={reviewing} label="Att granska" n={Object.keys(review.unresolved).length} onClick={() => setFlt('review')} testId="krav-flt-review" />}
        {CHIPS.filter(([k]) => (k !== 'osign' || edits === 'all') && (k === 'all' || k === 'osign' || k === flt || counts[k] > 0)).map(([k, label]) => (
          <FilterChip key={k} on={!reviewing && flt === k} label={label} n={counts[k]} onClick={() => setFlt(k)} testId={`krav-flt-${k}`} />
        ))}
      </div>

      {list.length === 0 && <div className="card" style={{ padding: '28px 22px', fontSize: 14, color: 'var(--ink-2)' }}>Inga leveranskrav i den här listan.</div>}

      {GROUPS.map((g) => {
        const rows = list.filter((k) => needsLine(k) === g.line)
        if (!rows.length) return null
        return (
          <section key={g.id} className="card" aria-label={g.title} data-testid={`krav-group-${g.id}`} style={{ overflow: 'hidden', marginBottom: 14 }}>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '2px 12px', alignItems: 'baseline', padding: '14px 20px 12px', borderBottom: '1px solid var(--head)' }}>
              <h2 style={{ margin: 0, fontSize: 15, fontWeight: 500 }}>{g.title}</h2>
              <span className="num" style={{ fontSize: 13, color: 'var(--ink-2)' }}>{plural(rows.length, 'rad', 'rader')}</span>
              <span style={{ fontSize: 13, color: 'var(--ink-2)', flexBasis: '100%' }}>{g.sub}</span>
            </div>
            {rows.map((k, i) => {
              const on = sel === 'k:' + k.id
              const kk = kravKey(k)
              const reason = reviewReason(review, k)
              const status = k.why ? SET_ASIDE : KR_ST[kk]
              const v = signoff[k.id]
              const linked = asks ? asksOf(k, asks) : []
              return (
                <div key={k.id} style={{ borderTop: i ? '1px solid var(--row)' : undefined, ...(on ? SEL_BG : null) }}>
                  <div data-testid={`krav-${k.id}`} {...rowKeys(() => select('k:' + k.id))} className="hov" aria-expanded={on} style={{ padding: '14px 20px 15px', cursor: 'pointer' }}>
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: '4px 10px', alignItems: 'center', fontSize: 13 }}>
                      <span style={{ color: 'var(--ink-2)' }}>{kindLabel(k)}</span>
                      {uniqRefs(k.refs, short).slice(0, 3).map((r, i) => <RefLink key={i} r={r} stop onClick={() => select('k:' + k.id, r)} />)}
                      <span style={{ marginLeft: 'auto', display: 'inline-flex', alignItems: 'center', gap: 14, fontSize: 13.5, color: 'var(--ink-2)', whiteSpace: 'nowrap' }}>
                        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 7 }}><KravGlyph s={reason ? 'utan' : kk} />{status}</span>
                        {v && <span data-testid={`krav-sign-${k.id}`} style={{ display: 'inline-flex', alignItems: 'center', gap: 7, color: 'var(--ink)' }}><StatusGlyph kind={v.ok ? 'check' : 'x'} />{v.ok ? 'Stämmer' : 'Stämmer inte'}</span>}
                      </span>
                    </div>
                    <div style={{ marginTop: 5, fontSize: 14.5, lineHeight: 1.55, color: 'var(--ink)' }}>{k.text}</div>
                    {reason && <div data-testid={`krav-review-${k.id}`} style={{ marginTop: 5, fontSize: 13, lineHeight: 1.5, color: '#874736' }}>{k.id} · {reason}</div>}
                    {k.why && <div data-testid={`krav-why-${k.id}`} style={{ marginTop: 4, fontSize: 13, lineHeight: 1.5, color: 'var(--ink-2)' }}>{k.why}</div>}
                    {!on && ((k.posts?.length ?? 0) > 0 || linked.length > 0) && (
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 9, alignItems: 'center' }}>
                        <span style={{ fontSize: 13, color: 'var(--ink-2)', marginRight: 2 }}>Finns i</span>
                        {k.posts?.slice(0, 6).map((nr) => {
                          const p = b.posts.find((x) => x.nr === nr)
                          return <PostChip key={nr} nr={nr} stop label={p ? `${p.nr} ${p.name}` : nr} />
                        })}
                        {k.posts && k.posts.length > 6 && <span className="num" style={{ fontSize: 13, color: 'var(--ink-2)' }}>+{k.posts.length - 6}</span>}
                        {linked.map((a) => (
                          <Link key={a.sel} data-testid={`krav-${k.id}-${a.sel}`} className="num" to={`/p/${id}/fragor?${new URLSearchParams({ sel: a.sel })}`}
                            onClick={(e) => { e.stopPropagation(); showPanel() }} style={{ ...CHIP, textDecoration: 'none' }}>{a.label}</Link>
                        ))}
                      </div>
                    )}
                  </div>
                  {on && <KravDetail k={k} />}
                </div>
              )
            })}
          </section>
        )
      })}
    </div>
  )
}
