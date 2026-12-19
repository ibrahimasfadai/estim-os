import { COUNTS } from '../../lib/marks'
import { chipNames, refKey, refLabel } from '../../lib/refs'
import type { Post, ProjectBundle, Ref } from '../../types/bundle'
import type { PostCalc } from '../../types/calc'
import type { QuantityCalculation } from '../../types/quality'

/** Match the selection used by the source panel. An observation index is never a row number. */
export function postEvidence(p: Post, b: Pick<ProjectBundle, 'qualityReview' | 'tables'>) {
  const check = b.qualityReview?.calculations?.[p.nr]
  if (!check) return { check, refs: p.refs, qtyRefs: p.qtyRefs ?? [] }
  const rows = b.tables.find((t) => t.id === COUNTS)?.rows
  const linked = new Set<string>()
  const parts = check.parts.map((part) => {
    const row = rows?.find((r) => r.id === part.row)
    const count = row?.posts?.includes(p.nr) ? row : undefined
    const source = count?.refs?.[0]
    if (source) linked.add(refKey(source))
    return { ...part, row: count?.id, source }
  })
  // Keep the post's other sources, without repeating a link for both scope and quantity.
  const remaining = (r: Ref) => !linked.has(refKey(r))
  const qtyRefs = (p.qtyRefs ?? []).filter(remaining)
  for (const r of qtyRefs) linked.add(refKey(r))
  return { check: { ...check, parts }, refs: p.refs.filter(remaining), qtyRefs }
}

// Keep small differences visible even where the ordinary quantity display rounds to two decimals.
const number = new Intl.NumberFormat('sv-SE', { maximumSignificantDigits: 17 })
const amount = (n: number | null, unit: string) => n == null ? 'Mängd okänd' : `${number.format(n)} ${unit || '· enhet okänd'}`
type Part = QuantityCalculation['parts'][number]
function role(part: Part, summed: boolean) {
  switch (part.role) {
    case 'add': return summed ? 'Ingår i summan' : 'Föreslagen del'
    case 'check': return 'Kontrollantal · adderas inte'
    case 'other': return 'Anges som annans del · kontrollera ansvar'
    default: return 'Oklart om den ingår'
  }
}

type Props = {
  check: ReturnType<typeof postEvidence>['check']
  current?: Pick<PostCalc, 'q' | 'qOverridden'>
  select: (sel: string) => void
  short: (doc: string) => string
}

export function Calculation({ check, current, select, short }: Props) {
  if (!check) return null
  const { status, proposed, total, delta, unit, reason, parts } = check
  const names = chipNames(parts.flatMap((p) => p.source ? [p.source] : []), (r) => refLabel(r, short))
  const terms = parts.filter((p) => p.role === 'add')
  const summed = total != null && terms.length > 0 && terms.every((p) => p.n != null)
  const edited = current && (current.qOverridden || (unit !== '%' && current.q !== proposed))
  const open = status !== 'supported' || !summed
  return (
    <section data-testid="post-calculation" style={{ marginTop: 12, fontSize: 13, lineHeight: 1.5, overflowWrap: 'anywhere' }}>
      {edited && <div data-testid="calculation-current" className="num" style={{ marginBottom: 8, fontWeight: 500 }}>Nu i kalkylen {amount(current.q, unit)} · ändrad mängd, ej kontrollerad</div>}
      <div style={{ background: 'var(--soft)', borderRadius: 10, padding: '9px 12px' }}>
        <div data-testid="calculation-status" style={{ fontWeight: 500, color: open ? 'var(--S-fg)' : undefined }}>
          Mängdkontroll vid läsningen · {open ? 'behöver granskas' : 'förslaget stämde'}
        </div>
        <div className="num" style={{ display: 'flex', flexWrap: 'wrap', gap: '0 14px', marginTop: 3 }}>
          <span data-testid="calculation-proposed">{proposed == null ? 'Mängdförslag saknas' : `Förslag ${amount(proposed, unit)}`}</span>
          <span data-testid="calculation-sum">{summed ? `Summa ${terms.map((p) => number.format(p.n!)).join(' + ')} = ${amount(total, unit)}` : 'Ingen säker summa'}</span>
          {summed && delta != null && delta !== 0 && <span data-testid="calculation-delta" style={{ fontWeight: 500 }}>Skillnad {delta > 0 && '+'}{amount(delta, unit)}</span>}
        </div>
        {reason && <div style={{ color: 'var(--ink-2)', marginTop: 3 }}>{reason}</div>}
      </div>
      {parts.map((part, i) => {
        const { row, source, what, action, item, spec, location } = part
        const work = [action, item, spec].filter(Boolean).join(' ')
        const description = [work, location].filter(Boolean).join(' · ') || what || 'Uppgift utan benämning'
        return (
          <div key={i} data-testid="calculation-part" style={{ borderBottom: '1px solid var(--row)', padding: '8px 0' }}>
            <div className="num" title={what}>{amount(part.n, part.unit)} · {description}</div>
            <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', gap: '2px 8px', color: 'var(--ink-2)', fontSize: 12.5 }}>
              <span>{role(part, summed)}</span>
              {!source && <span>Ingen kontrollerad källa</span>}
              {row && <button className="b hov" type="button" data-testid={`calculation-source-${row}`} title={source?.q}
                onClick={() => select(`row:${COUNTS}:${row}`)}
                style={{ color: 'var(--ink)', textDecoration: 'underline', textUnderlineOffset: 3, textAlign: 'left' }}>
                {source ? names.get(refKey(source)) : 'Visa mängdrad'} →
              </button>}
            </div>
          </div>
        )
      })}
    </section>
  )
}
