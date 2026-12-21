// Frågor och risker on a private reading (reference design §16): the questions to the client that the reading wrote, each with
// the hours of the posts it touches and its sources. The reading writes no risks, so only the questions show.
import type { ProjectBundle } from '../../types/bundle'
import type { CalcResult } from '../../types/calc'
import { LIVE, anbudLists, type AnbudItem } from '../../lib/truth'
import { chipNames, distinct, refKey, refLabel } from '../../lib/refs'
import { useProject } from '../context'
import { FilterChip, MAIN, PostChip, RefLink, SEL_BG, rowKeys } from './parts/an-ui'
import { fmtH1 } from './parts/ov-shared'

export interface Question extends AnbudItem {
  n: number
  /** The posts it touches that the calculation holds. */
  posts: string[]
  /** The hours of the posts it touches, or null when one of them is outside the total: its hours are unknown, so the sum
   * is not the question's. A question that touches no post touches the whole offer. */
  h: number | null
}

export function questions(b: Pick<ProjectBundle, 'flags' | 'krav'>, calc: Pick<CalcResult, 'posts'>, live = LIVE): Question[] {
  const touched = new Map<string, string[]>([...b.flags.map((f) => [`f:${f.id}`, f.posts] as const), ...b.krav.map((k) => [`k:${k.id}`, k.posts ?? []] as const)])
  return anbudLists(b, live).fragor.map((it, i) => {
    const posts = (touched.get(it.sel) ?? []).filter((nr) => calc.posts[nr])
    const known = posts.length > 0 && posts.every((nr) => calc.posts[nr].inTotal)
    return { ...it, posts, n: i + 1, h: known ? posts.reduce((a, nr) => a + calc.posts[nr].h, 0) : null }
  })
}

export default function Fragor() {
  const { b, calc } = useProject()
  const list = questions(b, calc)
  return (
    <div style={MAIN}>
      <div style={{ display: 'flex', gap: 6, marginBottom: 16 }}>
        <FilterChip on label="Frågor" n={list.length} onClick={() => {}} testId="fr-questions" />
      </div>
      {list.length > 0 && (
        <section className="card" style={{ overflow: 'hidden' }}>
          {list.map((q, i) => <Row key={q.sel} q={q} first={i === 0} />)}
        </section>
      )}
    </div>
  )
}

function Row({ q, first }: { q: Question; first: boolean }) {
  const { sel, select, doc } = useProject()
  const refs = distinct(q.refs)
  const names = chipNames(refs, (r) => refLabel(r, (d) => doc(d)?.short ?? d))
  return (
    <div data-testid={`fr-${q.sel}`} {...rowKeys(() => select(q.sel))} className="hov"
      style={{ padding: '18px 20px', borderTop: first ? undefined : '1px solid var(--row)', cursor: 'pointer', ...(sel === q.sel ? SEL_BG : null) }}>
      <div style={{ display: 'flex', gap: 12, alignItems: 'baseline' }}>
        <span className="num" style={{ flex: 'none', fontSize: 13.5, color: 'var(--ink-2)' }}>Fråga {q.n}</span>
        <span style={{ fontSize: 15, fontWeight: 500, lineHeight: 1.45, color: 'var(--ink)' }}>{q.title}</span>
      </div>
      {q.desc && <div style={{ marginTop: 6, fontSize: 13.5, lineHeight: 1.5, color: 'var(--ink-2)' }}>{q.desc}</div>}
      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 6, marginTop: 10, fontSize: 13.5 }}>
        <span className="num" style={{ marginRight: 4, color: 'var(--ink)' }}>{!q.posts.length ? 'Påverkar hela anbudet' : q.h == null ? 'Påverkar' : `Påverkar ${fmtH1(q.h)} h`}</span>
        {q.posts.map((nr) => <PostChip key={nr} nr={nr} stop />)}
        {refs.length > 0 && <span aria-hidden style={{ width: 1, height: 16, margin: '0 6px', background: 'var(--head)' }} />}
        {refs.map((r) => <RefLink key={refKey(r)} r={r} label={names.get(refKey(r))} stop onClick={() => select(q.sel, r)} />)}
      </div>
    </div>
  )
}
