/** Small shared pieces for Krav, Mängder, Frågor and Anbud (reference design chipS, post chips, ref links). */
import type { CSSProperties, KeyboardEvent, ReactNode } from 'react'
import type { Ref } from '../../../types/bundle'
import { refLabel } from '../../../lib/refs'
import { useProject } from '../../context'

export const SEL_BG: CSSProperties = { background: 'rgba(23,22,43,.045)', boxShadow: 'inset 2px 0 0 #17162B' }

/** Filter chip: 32h pill, ink when on (reference design chipS / chipN). */
export function FilterChip({ on, label, n, onClick, testId }: { on: boolean; label: string; n?: number; onClick: () => void; testId?: string }) {
  return (
    <button type="button" className="b" data-testid={testId} aria-pressed={on} onClick={onClick}
      style={{ display: 'inline-flex', alignItems: 'center', gap: 7, height: 34, padding: '0 13px', borderRadius: 999, fontSize: 13.5, fontWeight: 500, whiteSpace: 'nowrap', background: on ? '#17162B' : 'var(--chip)', color: on ? '#fff' : 'var(--ink)' }}>
      {label}
      {n != null && <span className="num" style={{ fontSize: 12, fontWeight: 500, color: on ? '#D4D4D8' : 'var(--ink-2)' }}>{n}</span>}
    </button>
  )
}

/** A chip that leads to a post, a question or a risk (reference design §10, Linked). */
export const CHIP: CSSProperties = { fontSize: 13, color: 'var(--ink-2)', background: 'var(--chip)', boxShadow: 'inset 0 0 0 1px rgba(0,0,0,.07)', borderRadius: 6, padding: '2px 8px', maxWidth: 260 }

/** Post number chip (radius 6, inset ring). Selects the post. */
export function PostChip({ nr, label, stop }: { nr: string; label?: string; stop?: boolean }) {
  const { select, b } = useProject()
  const p = b.posts.find((x) => x.nr === nr)
  if (!p) return null
  return (
    <button type="button" className="b num" title={`${p.nr} ${p.name}`}
      onClick={(e) => { if (stop) e.stopPropagation(); select('p:' + nr) }}
      style={CHIP}>
      <span className="ell" style={{ display: 'block' }}>{label ?? nr}</span>
    </button>
  )
}

/** "ca" before a count taken from a drawing the tender calls a guide, and before a line that rests on one
 * (b/guides.json): a click selects the line sel and opens the page that says so. No quote shows, tooltip included (D63). */
export function GuideMark({ sel, why }: { sel: string; why: Ref }) {
  const { select } = useProject()
  return (
    <button type="button" className="b" data-testid="guide" title="Underlaget kallar ritningen vägledande"
      onClick={(e) => { e.stopPropagation(); select(sel, why) }} onKeyDown={(e) => e.stopPropagation()}
      style={{ fontSize: 'inherit', color: 'inherit', textDecoration: 'underline', textDecorationColor: 'rgba(23,22,43,.28)', textUnderlineOffset: 3 }}>
      ca
    </button>
  )
}

/** Underlined source link ("E-BSK s. 13"); label names it when the line has more than one source on a page. */
export function RefLink({ r, label, onClick, stop }: { r: Ref; label?: string; onClick: () => void; stop?: boolean }) {
  const { doc } = useProject()
  return (
    <button type="button" className="b num" onClick={(e) => { if (stop) e.stopPropagation(); onClick() }}
      style={{ fontSize: 13, color: 'var(--ink-2)', textDecoration: 'underline', textDecorationColor: 'rgba(23,22,43,.28)', textUnderlineOffset: 3, padding: '2px 3px' }}>
      {label ?? refLabel(r, (d) => doc(d)?.short ?? d)}
    </button>
  )
}

export function CardHead({ title, count, right }: { title: string; count?: ReactNode; right?: ReactNode }) {
  return (
    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap', padding: '16px 18px 12px' }}>
      <div style={{ display: 'flex', alignItems: 'baseline', gap: 10, minWidth: 0 }}>
        <h2 style={{ margin: 0, fontSize: 15, fontWeight: 500, color: 'var(--ink)' }}>{title}</h2>
        {count != null && <span className="num" style={{ fontSize: 13, color: 'var(--ink-2)' }}>{count}</span>}
      </div>
      {right}
    </div>
  )
}

/** Main column padding as in the reference design's project <main>. */
export const MAIN: CSSProperties = { padding: '22px 28px 64px', minWidth: 0 }

/** Activates on Enter/Space for div rows that contain buttons (no nested <button>). */
export const rowKeys = (go: () => void) => ({
  role: 'button' as const,
  tabIndex: 0,
  onClick: go,
  onKeyDown: (e: KeyboardEvent) => { if ((e.key === 'Enter' || e.key === ' ') && e.target === e.currentTarget) { e.preventDefault(); go() } },
})

/** One link per label: two quotes on the same page show as one "E-BSK s. 5" (the first ref is kept). */
export function uniqRefs(refs: Ref[], short: (d: string) => string): Ref[] {
  const seen = new Set<string>()
  return refs.filter((r) => { const k = refLabel(r, short); if (seen.has(k)) return false; seen.add(k); return true })
}
