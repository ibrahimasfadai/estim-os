// Owner: U4. Leveranskrav (reference design map §10): the summary card, the filter chips and one list card, work and
// material first. A row shows its page links, its status and the posts it is in; a page link opens the page in Underlag
// with the row's quote as a hit, and a post chip opens the post in the Källpanel.
import { useMemo, useState } from 'react'
import { Link } from 'react-router'
import { useProject } from '../context'
import { useOpenInUnderlag, useReturned } from '../underlag'
import { showPanel } from '../../state/store'
import { asksOf, frLists } from './Fragor'
import { CHIP, FilterChip, MAIN, PostChip, RefLink, SEL_BG, rowKeys, uniqRefs } from './parts/an-ui'
import { KR_ST, KravGlyph } from './parts/kr-status'
import { fmtNum } from '../../lib/format'
import { type KravKey, kravKey, needsLine } from '../../lib/truth'
import type { Krav as KravRow, ProjectId } from '../../types/bundle'
import { sessionMap } from '../../projects'

type Filter = 'utan' | 'kalkyl' | 'all'
/** The reference design's chips, each with its count. */
const CHIPS: [Filter, string][] = [['utan', 'Utan post i kalkylen'], ['kalkyl', 'Kopplade'], ['all', 'Alla']]
/** Rows shown before "Visa {n} till". */
const PAGE = 20
const linked = (s: KravKey) => s === 'kalkyl' || s === 'fraga'
const matches = (f: Filter, k: KravRow) => f === 'all' || (f === 'kalkyl' ? linked(kravKey(k)) : kravKey(k) === f)
/** The filter last chosen, which the way back from Underlag shows again (§7.5). */
const filterMem = sessionMap<ProjectId, Filter>()

export default function Krav() {
  const { id, b, calc, sel, select, doc } = useProject()
  const toUnderlag = useOpenInUnderlag()
  const returned = useReturned()
  const asks = useMemo(() => frLists(b, calc), [b, calc])
  const short = (d: string) => doc(d)?.short ?? d
  const all = b.krav
  const [flt, setFilter] = useState<Filter>(() => (returned ? filterMem.get(id) : undefined) ?? (all.some((k) => kravKey(k) === 'utan') ? 'utan' : 'all'))
  const [more, setMore] = useState(false)
  const setFlt = (f: Filter) => { setFilter(f); filterMem.set(id, f); setMore(false) }
  const counts = Object.fromEntries(CHIPS.map(([f]) => [f, all.filter((k) => matches(f, k)).length])) as Record<Filter, number>
  const list = all.filter((k) => matches(flt, k))
  const rows = [...list.filter((k) => needsLine(k)), ...list.filter((k) => !needsLine(k))]
  const at = rows.findIndex((k) => sel === 'k:' + k.id)
  const shown = more ? rows : rows.slice(0, Math.max(PAGE, at + 1))
  const open = flt !== 'utan'

  return (
    <div style={MAIN}>
      <div className="card" data-testid="krav-head" style={{ padding: '18px 20px 18px', marginBottom: 16 }}>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px 24px', alignItems: 'baseline' }}>
          <span className="num" style={{ fontSize: 19, fontWeight: 500, letterSpacing: '-0.01em' }}>{fmtNum(all.length)} {b.copy.kravTitle || 'leveranskrav'}</span>
          <span className="num" style={{ fontSize: 13, color: 'var(--ink-2)' }}>{fmtNum(counts.kalkyl)} kopplade</span>
        </div>
        {all.length > 0 && (
          <div aria-hidden style={{ display: 'flex', gap: 3, height: 4, marginTop: 14 }}>
            {counts.kalkyl > 0 && <span style={{ flex: `${counts.kalkyl} 1 0`, borderRadius: 2, background: 'var(--ink-2)' }} />}
            {all.length > counts.kalkyl && <span style={{ flex: `${all.length - counts.kalkyl} 1 0`, borderRadius: 2, background: 'var(--line)' }} />}
          </div>
        )}
      </div>

      <div style={{ display: 'flex', gap: 6, marginBottom: 14, flexWrap: 'wrap' }}>
        {CHIPS.map(([f, label]) => <FilterChip key={f} on={flt === f} label={label} n={counts[f]} onClick={() => setFlt(f)} testId={`krav-flt-${f}`} />)}
      </div>

      {rows.length === 0 ? <div className="card" style={{ padding: '28px 22px', fontSize: 14, color: 'var(--ink-2)' }}>Inga leveranskrav i den här listan.</div> : (
        <section className="card" style={{ overflow: 'hidden', marginBottom: 14 }}>
          {shown.map((k, i) => {
            const on = sel === 'k:' + k.id
            const kk = kravKey(k)
            const asked = asksOf(k, asks)
            return (
              <div key={k.id} style={{ borderTop: i ? '1px solid var(--row)' : undefined, ...(on ? SEL_BG : null) }}>
                <div data-testid={`krav-${k.id}`} {...rowKeys(() => select('k:' + k.id))} className="hov" style={{ padding: '14px 20px 15px', cursor: 'pointer' }}>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: '4px 10px', alignItems: 'center', fontSize: 13 }}>
                    {uniqRefs(k.refs, short).slice(0, 3).map((r, j) => <RefLink key={j} r={r} stop onClick={() => toUnderlag(r, 'k:' + k.id)} />)}
                    {open && needsLine(k) && (linked(kk) || kk === 'utan') && <span style={{ color: 'var(--ink)' }}>Kan påverka priset</span>}
                    {open && <span style={{ marginLeft: 'auto', display: 'inline-flex', alignItems: 'center', gap: 7, fontSize: 13.5, color: 'var(--ink-2)', whiteSpace: 'nowrap' }}><KravGlyph s={kk} />{KR_ST[kk]}</span>}
                  </div>
                  <div style={{ marginTop: 5, fontSize: 14.5, lineHeight: 1.55, color: 'var(--ink)' }}>{k.text}</div>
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
