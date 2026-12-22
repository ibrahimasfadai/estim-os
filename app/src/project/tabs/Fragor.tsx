// Frågor och risker on a private reading (reference design §16): the questions to the client and the notes for the offer
// that the reading wrote, the notes as its risks, each with what it touches in the calculation and its sources. The
// reading gives a risk no level, so a risk row has none.
import { useState } from 'react'
import type { Krav, ProjectBundle, Ref } from '../../types/bundle'
import type { CalcResult } from '../../types/calc'
import { LIVE, anbudLists, type AnbudItem } from '../../lib/truth'
import { chipNames, distinct, refKey, refLabel } from '../../lib/refs'
import { useProject } from '../context'
import { FilterChip, MAIN, PostChip, RefLink, SEL_BG, rowKeys } from './parts/an-ui'
import { fmtH1 } from './parts/ov-shared'

/** What an item touches in the calculation: no post, posts that all count in the total with their hours, or posts of
 * which some are outside the total, named, since their hours are unknown. */
export type Effect = { kind: 'none' } | { kind: 'hours'; h: number } | { kind: 'unpriced'; nrs: string[] }
export interface Item extends AnbudItem {
  /** The posts it touches that the calculation holds. */
  posts: string[]
  effect: Effect
}
export type FrList = 'fragor' | 'risker'

export function frLists(b: Pick<ProjectBundle, 'flags' | 'krav'>, calc: Pick<CalcResult, 'posts'>, live = LIVE): Record<FrList, Item[]> {
  const touched = new Map<string, string[]>([...b.flags.map((f) => [`f:${f.id}`, f.posts] as const), ...b.krav.map((k) => [`k:${k.id}`, k.posts ?? []] as const)])
  const item = (it: AnbudItem): Item => {
    const posts = (touched.get(it.sel) ?? []).filter((nr) => calc.posts[nr])
    const nrs = posts.filter((nr) => !calc.posts[nr].inTotal)
    const effect: Effect = !posts.length ? { kind: 'none' }
      : nrs.length ? { kind: 'unpriced', nrs } : { kind: 'hours', h: posts.reduce((a, nr) => a + calc.posts[nr].h, 0) }
    return { ...it, posts, effect }
  }
  const lists = anbudLists(b, live)
  return { fragor: lists.fragor.map(item), risker: lists.forbehall.map(item) }
}

const TAG: Record<FrList, string> = { fragor: 'Fråga', risker: 'Risk' }

/** Two quotes on one page that share a line. */
const overlap = (a: Ref, b: Ref) => a.d === b.d && a.p === b.p && a.line != null && b.line != null
  && a.line <= (b.endLine ?? b.line) && b.line <= (a.endLine ?? a.line)

/** The questions and risks a requirement leads to (reference design §10, Linked, where a source box overlaps the row):
 * itself when it is a question, and each whose quote shares a line with one of its own. */
export function asksOf(k: Krav, lists: Record<FrList, Item[]>) {
  return (['fragor', 'risker'] as const).flatMap((l) => lists[l]
    .filter((it) => it.sel === `k:${k.id}` || it.refs.some((r) => k.refs.some((q) => overlap(r, q))))
    .map((it) => ({ sel: it.sel, label: `${TAG[l]} ${it.n}` })))
}

/** A question without posts touches the whole offer; a risk without posts has none in the calculation. */
const NONE: Record<FrList, string> = { fragor: 'Påverkar hela anbudet', risker: 'Ingen post i kalkylen' }
const effectText = (e: Effect, list: FrList) =>
  e.kind === 'hours' ? `Påverkar ${fmtH1(e.h)} h` : e.kind === 'unpriced' ? `Påverkar ${e.nrs.join(', ')} · pris saknas` : NONE[list]

export default function Fragor() {
  const { b, calc, sel } = useProject()
  const lists = frLists(b, calc)
  const own = (s: string | null): FrList | null => (lists.risker.some((r) => r.sel === s) ? 'risker' : lists.fragor.some((r) => r.sel === s) ? 'fragor' : null)
  const [list, setList] = useState<FrList>(() => own(sel) ?? 'fragor')
  // the tab stays mounted from one item to the next, so an item chosen elsewhere (Sök) brings its own list up
  const [seen, setSeen] = useState(sel)
  if (sel !== seen) {
    setSeen(sel)
    const l = own(sel)
    if (l) setList(l)
  }
  const items = lists[list]
  return (
    <div style={MAIN}>
      <div style={{ display: 'flex', gap: 6, marginBottom: 16 }}>
        <FilterChip on={list === 'fragor'} label="Frågor" n={lists.fragor.length} onClick={() => setList('fragor')} testId="fr-questions" />
        <FilterChip on={list === 'risker'} label="Risker" n={lists.risker.length} onClick={() => setList('risker')} testId="fr-risks" />
      </div>
      {items.length > 0 && (
        <section className="card" style={{ overflow: 'hidden' }}>
          {items.map((it, i) => <Row key={it.sel} it={it} list={list} first={i === 0} />)}
        </section>
      )}
    </div>
  )
}

function Row({ it, list, first }: { it: Item; list: FrList; first: boolean }) {
  const { sel, select, doc } = useProject()
  const refs = distinct(it.refs)
  const names = chipNames(refs, (r) => refLabel(r, (d) => doc(d)?.short ?? d))
  return (
    <div data-testid={`fr-${it.sel}`} {...rowKeys(() => select(it.sel))} aria-current={sel === it.sel ? 'true' : undefined} className="hov"
      style={{ padding: '18px 20px', borderTop: first ? undefined : '1px solid var(--row)', cursor: 'pointer', ...(sel === it.sel ? SEL_BG : null) }}>
      <div style={{ display: 'flex', gap: 12, alignItems: 'baseline' }}>
        <span className="num" style={{ flex: 'none', fontSize: 13.5, color: 'var(--ink-2)' }}>{TAG[list]} {it.n}</span>
        <span style={{ fontSize: 15, fontWeight: 500, lineHeight: 1.45, color: 'var(--ink)' }}>{it.title}</span>
      </div>
      {it.desc && <div style={{ marginTop: 6, fontSize: 13.5, lineHeight: 1.5, color: 'var(--ink-2)' }}>{it.desc}</div>}
      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 6, marginTop: 10, fontSize: 13.5 }}>
        <span className="num" style={{ marginRight: 4, color: 'var(--ink)' }}>{effectText(it.effect, list)}</span>
        {it.posts.map((nr) => <PostChip key={nr} nr={nr} stop />)}
        {refs.length > 0 && <span aria-hidden style={{ width: 1, height: 16, margin: '0 6px', background: 'var(--head)' }} />}
        {refs.map((r) => <RefLink key={refKey(r)} r={r} label={names.get(refKey(r))} stop onClick={() => select(it.sel, r)} />)}
      </div>
    </div>
  )
}
