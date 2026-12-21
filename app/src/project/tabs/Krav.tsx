// Owner: U4. Leveranskrav (reference design map §10): the check card of the compiled-in projects, the summary card,
// the filter chips and one list card, work and material first. A row shows its page links, its status and the posts
// it is in; a page link opens the page in Underlag with the row's quote as a hit, and a post chip opens the post in the
// Källpanel. On the local server a selected row opens the sign-off (parts/kr-row.tsx).
import { useMemo, useState } from 'react'
import { Link } from 'react-router'
import { useProject } from '../context'
import { useOpenInUnderlag, useReturned } from '../underlag'
import { showPanel } from '../../state/store'
import { asksOf, frLists } from './Fragor'
import { CHIP, FilterChip, MAIN, PostChip, RefLink, SEL_BG, rowKeys, uniqRefs } from './parts/an-ui'
import { KR_ST, KravGlyph } from './parts/kr-status'
import { kravMotKalkyl } from './parts/kr-mot'
import { KravDetail } from './parts/kr-row'
import { refLabel } from '../../lib/refs'
import { fmtNum } from '../../lib/format'
import { type KravKey, kravKey, needsLine, signCount, signText } from '../../lib/truth'
import type { Krav as KravRow, ProjectId } from '../../types/bundle'
import type { Signoff } from '../../state/store'
import { sessionMap } from '../../projects'
import { StatusGlyph } from '../../ui/StatusGlyph'

type Filter = 'utan' | 'kalkyl' | 'osign' | 'fel' | 'all'
/** The reference design's chips, each with its count; the local server's sign-off chips sit where it has "Bedömda av dig". */
const CHIPS: [Filter, string][] = [['utan', 'Utan post i kalkylen'], ['kalkyl', 'Kopplade'], ['osign', 'Inte signerade'], ['fel', 'Stämmer inte'], ['all', 'Alla']]
const SIGN: Filter[] = ['osign', 'fel']
/** Rows shown before "Visa {n} till". */
const PAGE = 20
const linked = (s: KravKey) => s === 'kalkyl' || s === 'fraga'
const matches = (f: Filter, k: KravRow, v: Signoff | undefined) =>
  f === 'all' ? true : f === 'osign' ? !v : f === 'fel' ? v?.ok === false : f === 'kalkyl' ? linked(kravKey(k)) : kravKey(k) === f
/** The filter last chosen, which the way back from Underlag shows again (§7.5). */
const filterMem = sessionMap<ProjectId, Filter>()

export default function Krav() {
  const { id, b, calc, st, sel, select, doc, edits, review } = useProject()
  const toUnderlag = useOpenInUnderlag()
  const returned = useReturned()
  const kmot = useMemo(() => kravMotKalkyl(b, calc), [b, calc])
  // Frågor och risker is open on a private reading alone (app/nav.ts)
  const asks = useMemo(() => (review ? frLists(b, calc) : null), [b, calc, review])
  const short = (d: string) => doc(d)?.short ?? d
  const all = b.krav
  const signing = edits === 'all'
  const signoff: Record<string, Signoff> = (signing && st.signoff) || {}
  const [flt, setFilter] = useState<Filter>(() => (returned ? filterMem.get(id) : undefined) ?? (all.some((k) => kravKey(k) === 'utan') ? 'utan' : 'all'))
  const [more, setMore] = useState(false)
  const setFlt = (f: Filter) => { setFilter(f); filterMem.set(id, f); setMore(false) }
  const counts = Object.fromEntries(CHIPS.map(([f]) => [f, all.filter((k) => matches(f, k, signoff[k.id])).length])) as Record<Filter, number>
  const chips = CHIPS.filter(([f]) => !SIGN.includes(f) || (signing && (f === 'osign' || f === flt || counts[f] > 0)))
  const list = all.filter((k) => matches(flt, k, signoff[k.id]))
  const rows = [...list.filter((k) => needsLine(k)), ...list.filter((k) => !needsLine(k))]
  const at = rows.findIndex((k) => sel === 'k:' + k.id)
  const shown = more ? rows : rows.slice(0, Math.max(PAGE, at + 1))
  const open = flt !== 'utan'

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
                  {r.ref && <button className="b num" onClick={() => toUnderlag(r.ref!, 'k:' + r.kravId)} style={{ color: 'var(--ink-2)', textDecoration: 'underline', textDecorationColor: 'rgba(23,22,43,.25)', textUnderlineOffset: 3 }}>{refLabel(r.ref, (d) => doc(d)?.short ?? d)}</button>}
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
          <span className="num" style={{ fontSize: 19, fontWeight: 500, letterSpacing: '-0.01em' }}>{fmtNum(all.length)} {b.copy.kravTitle || 'leveranskrav'}</span>
          <span className="num" style={{ fontSize: 13, color: 'var(--ink-2)' }}>{fmtNum(counts.kalkyl)} kopplade</span>
          {signing && <span className="num" data-testid="krav-signed" style={{ fontSize: 14, color: 'var(--ink)' }}>{signText(signCount(all, signoff))}</span>}
        </div>
        {b.kravNotRead && b.kravNotRead.length > 0 && (
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginTop: 10, fontSize: 13.5, color: 'var(--ink)' }}>
            <span aria-hidden style={{ display: 'inline-block', width: 9, height: 9, flex: 'none', background: 'linear-gradient(45deg,transparent 41%,#B9705F 41%,#B9705F 59%,transparent 59%),linear-gradient(-45deg,transparent 41%,#B9705F 41%,#B9705F 59%,transparent 59%)' }} />
            <span>Inte genomgångna för leveranskrav: {b.kravNotRead.join(', ')}</span>
          </div>
        )}
        {all.length > 0 && (
          <div aria-hidden style={{ display: 'flex', gap: 3, height: 4, marginTop: 14 }}>
            {counts.kalkyl > 0 && <span style={{ flex: `${counts.kalkyl} 1 0`, borderRadius: 2, background: 'var(--ink-2)' }} />}
            {all.length > counts.kalkyl && <span style={{ flex: `${all.length - counts.kalkyl} 1 0`, borderRadius: 2, background: 'var(--line)' }} />}
          </div>
        )}
      </div>

      <div style={{ display: 'flex', gap: 6, marginBottom: 14, flexWrap: 'wrap' }}>
        {chips.map(([f, label]) => <FilterChip key={f} on={flt === f} label={label} n={counts[f]} onClick={() => setFlt(f)} testId={`krav-flt-${f}`} />)}
      </div>

      {rows.length === 0 ? <div className="card" style={{ padding: '28px 22px', fontSize: 14, color: 'var(--ink-2)' }}>Inga leveranskrav i den här listan.</div> : (
        <section className="card" style={{ overflow: 'hidden', marginBottom: 14 }}>
          {shown.map((k, i) => {
            const on = sel === 'k:' + k.id
            const kk = kravKey(k)
            const v = signoff[k.id]
            const asked = asks ? asksOf(k, asks) : []
            return (
              <div key={k.id} style={{ borderTop: i ? '1px solid var(--row)' : undefined, ...(on ? SEL_BG : null) }}>
                <div data-testid={`krav-${k.id}`} {...rowKeys(() => select('k:' + k.id))} className="hov" aria-expanded={signing ? on : undefined} style={{ padding: '14px 20px 15px', cursor: 'pointer' }}>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: '4px 10px', alignItems: 'center', fontSize: 13 }}>
                    {uniqRefs(k.refs, short).slice(0, 3).map((r, j) => <RefLink key={j} r={r} stop onClick={() => toUnderlag(r, 'k:' + k.id)} />)}
                    {open && kk === 'utan' && <span style={{ color: 'var(--ink)' }}>Kan påverka priset</span>}
                    {(open || v) && (
                      <span style={{ marginLeft: 'auto', display: 'inline-flex', alignItems: 'center', gap: 14, fontSize: 13.5, color: 'var(--ink-2)', whiteSpace: 'nowrap' }}>
                        {open && <span style={{ display: 'inline-flex', alignItems: 'center', gap: 7 }}><KravGlyph s={kk} />{KR_ST[kk]}</span>}
                        {v && <span data-testid={`krav-sign-${k.id}`} style={{ display: 'inline-flex', alignItems: 'center', gap: 7, color: 'var(--ink)' }}><StatusGlyph kind={v.ok ? 'check' : 'x'} />{v.ok ? 'Stämmer' : 'Stämmer inte'}</span>}
                      </span>
                    )}
                  </div>
                  <div style={{ marginTop: 5, fontSize: 14.5, lineHeight: 1.55, color: 'var(--ink)' }}>{k.text}</div>
                  {k.why && <div data-testid={`krav-why-${k.id}`} style={{ marginTop: 4, fontSize: 13, lineHeight: 1.5, color: 'var(--ink-2)' }}>{k.why}</div>}
                  {((k.posts?.length ?? 0) > 0 || asked.length > 0) && (
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 9, alignItems: 'center' }}>
                      <span style={{ fontSize: 13, color: 'var(--ink-2)', marginRight: 2 }}>Finns i</span>
                      {k.posts?.slice(0, 6).map((nr) => {
                        const p = b.posts.find((x) => x.nr === nr)
                        return <PostChip key={nr} nr={nr} stop label={p ? `${p.nr} ${p.name}` : nr} />
                      })}
                      {k.posts && k.posts.length > 6 && <span className="num" style={{ fontSize: 13, color: 'var(--ink-2)' }}>+{k.posts.length - 6}</span>}
                      {asked.map((a) => (
                        <Link key={a.sel} data-testid={`krav-${k.id}-${a.sel}`} className="num" to={`/p/${id}/fragor?${new URLSearchParams({ sel: a.sel })}`}
                          onClick={(e) => { e.stopPropagation(); showPanel() }} style={{ ...CHIP, textDecoration: 'none' }}>{a.label}</Link>
                      ))}
                    </div>
                  )}
                </div>
                {on && signing && <KravDetail k={k} />}
              </div>
            )
          })}
          {shown.length < rows.length && (
            <button className="b hov num" data-testid="krav-more" onClick={() => setMore(true)} style={{ display: 'block', width: '100%', padding: '13px 20px', borderTop: '1px solid var(--row)', fontSize: 13, color: 'var(--ink-2)', textAlign: 'left' }}>
              Visa {fmtNum(rows.length - shown.length)} till
            </button>
          )}
        </section>
      )}
    </div>
  )
}
