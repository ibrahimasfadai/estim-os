import type { Norm } from '../types/bundle'
import { fmtT } from '../lib/format'
/** "Sektionsdata El · E7214576 Armatur · 0,41 h" */
export function NormChip({ norm, add }: { norm?: Norm; add?: { h: number; label: string } }) {
  if (!norm && !add) return null
  return (
    <span style={{ display: 'inline-flex', flexWrap: 'wrap', gap: 6, alignItems: 'center' }}>
      {norm && (
        <span className="num" style={chip}>
          <span style={{ color: 'var(--ink-2)' }}>Sektionsdata El</span>
          <span style={{ color: 'var(--faint)' }}>·</span>{norm.code} {norm.label}
          <span style={{ color: 'var(--faint)' }}>·</span>{fmtT(norm.h)} h
        </span>
      )}
      {add && <span className="num" style={{ ...chip, background: 'var(--A-bg)', color: 'var(--A-fg)' }}>+{fmtT(add.h)} h {add.label}</span>}
    </span>
  )
}
const chip = { display: 'inline-flex', gap: 6, alignItems: 'center', height: 26, padding: '0 11px', borderRadius: 999, background: 'var(--chip)', fontSize: 13, color: 'var(--ink)' } as const
