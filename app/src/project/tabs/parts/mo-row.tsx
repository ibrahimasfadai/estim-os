// Owner: U2. Moment: one post row (Main.dc.html tabKalk 622–633). The row is a button: it selects the post, and the
// Källpanel shows it with its quantity field (Kallpanel/Quantity.tsx).
import type { CSSProperties } from 'react'
import { FileText, MessageSquare } from 'lucide-react'
import { useProject } from '../../context'
import { refLabel } from '../../../lib/refs'
import type { Post, Ref } from '../../../types/bundle'
import type { PostCalc } from '../../../types/calc'
import { fmtNum, fmtT } from '../../../lib/format'
import { setOverride } from '../../../state/store'
import { LevelChip } from '../../../ui/LevelChip'
import { byColleague, noSourceText, uncountedPost, unknownQty } from '../../../lib/truth'
import { fmtH1, fmtQ } from './ov-shared'
import { NumInput } from './mo-input'
import { useGuides } from '../../../viewers/data'
import { GuideMark } from './an-ui'
import { useMe } from '../../../app/me'

export const GRID = '36px minmax(0,1fr) 96px 66px 116px'
export const gridRow = (extra: CSSProperties = {}): CSSProperties => ({ display: 'grid', gridTemplateColumns: GRID, gap: 10, alignItems: 'start', width: '100%', ...extra })

export const fmtRate = (t: number) => { const v = Math.round(t * 1000) / 10; return (v < 0 ? '−' : '') + fmtNum(Math.abs(v), Number.isInteger(v) ? 0 : 1) }
const qUnit = (q: number, unit: string) => `${fmtQ(q)} ${unit}`

/** "825 st × 0,55 h = 453,8 h" and friends. */
export function formulaText(p: Post, c: PostCalc): string {
  if (uncountedPost(p)) return ''
  if (p.lvl === 'EXT') return p.note || 'Ingår inte i timmarna'
  if (p.pctOf) return `${fmtRate(c.t)} % av ${fmtH1(c.q ?? 0)} h = ${fmtH1(c.hRaw)} h`
  if (c.q == null || unknownQty(c)) return 'Mängd saknas i underlaget'
  const approx = c.lvl === 'SM' ? '≈ ' : ''
  const tail = c.lvl === 'SM' ? ', utanför kalkylen' : ''
  if (p.unit === 'h' && c.t === 1) return `${approx}${fmtH1(c.q)} h${tail}`
  const pre = c.qSrc === 'formula' && p.formula?.label ? `${p.formula.label} = ` : ''
  return `${approx}${pre}${qUnit(c.q, p.unit)} × ${fmtT(c.t)} h = ${fmtH1(c.hRaw)} h${tail}`
}

export function useRefText() {
  const { doc } = useProject()
  return (r: Ref) => refLabel(r, (d) => doc(d)?.short ?? d, (d) => doc(d)?.pages.length ?? 0)
}

/** `selected` while the Källpanel shows the post. */
export function PostRow({ p, selected }: { p: Post; selected: boolean }) {
  const { id, calc, st, select, edits, review } = useProject()
  const me = useMe((s) => s.me?.email)
  const refText = useRefText()
  const c = calc.posts[p.nr]
  const note = st.notes?.[p.nr]
  const guide = useGuides(id)?.posts[p.nr]?.[0]
  if (!c) return null
  const choose = () => select('p:' + p.nr)
  const unknown = unknownQty(c)
  const hoursTxt = p.lvl === 'EXT' || unknown ? '–' : c.q == null ? '–' : (c.lvl === 'SM' ? '≈ ' : '') + fmtH1(c.hRaw)
  const qtyTxt = p.pctOf ? `${fmtH1(c.q ?? 0)} h` : unknown || c.q == null ? '–' : (c.lvl === 'SM' ? '≈ ' : '') + fmtQ(c.q)
  const srcRefs = [...(p.qtyRefs ?? []), ...p.refs]
  const srcTxt = srcRefs.length ? [...new Set(srcRefs.map(refText))].slice(0, 3).join(' · ') : ''
  const noSrc = uncountedPost(p) ? null : noSourceText(p)
  const stripe = selected ? 'inset 3px 0 0 var(--ink)' : `inset 3px 0 0 ${c.lvl === 'I' || c.lvl === 'SC' ? '#4A4870' : c.lvl === 'B' ? '#5E8A70' : c.lvl === 'R' ? '#B4CBBC' : c.lvl === 'SM' ? '#D39484' : c.lvl === 'A' ? '#D6BFA0' : 'transparent'}`

  return (
    <div style={{ borderBottom: '1px solid var(--row)' }}>
      <div role="button" tabIndex={0} aria-current={selected || undefined} data-testid={`post-${p.nr}`} className="hov" onClick={choose}
        onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); choose() } }}
        style={gridRow({ padding: '13px 16px', cursor: 'pointer', boxShadow: stripe, background: selected ? 'var(--soft)' : undefined })}>
        <span className="num" style={{ fontSize: 13, lineHeight: '19px', color: 'var(--ink-2)' }}>{p.nr}</span>
        <span style={{ minWidth: 0 }}>
          <span style={{ display: 'block', fontSize: 14, lineHeight: '19px' }}>{p.name}</span>
          <span className="num" style={{ display: 'block', fontSize: 12.5, lineHeight: 1.45, marginTop: 3, color: 'var(--ink)', whiteSpace: 'normal' }}>{formulaText(p, c)}</span>
          {(srcTxt || noSrc) && (
            <span style={{ display: 'flex', alignItems: 'center', gap: 6, marginTop: 4, minWidth: 0, flexWrap: 'wrap' }}>
              {srcTxt && <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5, fontSize: 12, color: 'var(--ink-2)', minWidth: 0 }}><FileText size={12} strokeWidth={1.6} style={{ flex: 'none' }} /><span className="ell">{srcTxt}</span></span>}
              {noSrc && <span data-testid={`nosrc-${p.nr}`} style={{ fontSize: 12, color: 'var(--ink-2)' }}>{noSrc}</span>}
            </span>
          )}
          {note && (
            <span data-testid={`note-row-${p.nr}`} style={{ display: 'flex', alignItems: 'baseline', gap: 6, marginTop: 4, fontSize: 12.5, lineHeight: 1.45 }}>
              <MessageSquare size={12} strokeWidth={1.6} style={{ flex: 'none', position: 'relative', top: 1 }} />
              <span style={{ minWidth: 0, overflowWrap: 'anywhere', whiteSpace: 'pre-wrap', display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden' }}>{note}</span>
            </span>
          )}
        </span>
        <span className="num" style={{ textAlign: 'right', fontSize: 13.5, lineHeight: '19px' }}>
          {p.pctOf
            ? (p.editableRate && edits === 'all'
              ? <NumInput value={Math.round(c.t * 1000) / 10} format={(v) => fmtNum(v, Number.isInteger(v) ? 0 : 1)} width={42} suffix="%" testId={`rate-${p.nr}`} label={`Andel för ${p.nr}`}
                  onCommit={(v) => setOverride(id, p.nr, { t: v == null ? undefined : v / 100 })} style={{ height: 28, marginTop: -5 }} />
              : `${fmtRate(c.t)} %`)
            : <>{guide && c.q != null && !c.qOverridden && !unknown && <><GuideMark sel={'p:' + p.nr} why={guide} /> </>}{qtyTxt} <span style={{ color: 'var(--ink-2)', fontSize: 13 }}>{p.unit}</span></>}
        </span>
        <span className="num" style={{ textAlign: 'right', fontSize: 13.5, lineHeight: '19px', fontWeight: 500, color: c.inTotal ? 'var(--ink)' : 'var(--ink-2)' }}>{hoursTxt}</span>
        <span style={{ display: 'flex', minHeight: 19, alignItems: 'center', paddingLeft: 6 }}>{!uncountedPost(p) && <LevelChip bare lvl={c.lvl} q={c.q} colleague={byColleague(review, p.nr, me)} />}</span>
      </div>
    </div>
  )
}
