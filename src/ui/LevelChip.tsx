import type { RuntimeLvl } from '../types/bundle'
import { LV } from './level'
import { StatusGlyph } from './StatusGlyph'
/** Glyph + muted label, no background (the reference design's pill()). */
export function LevelChip({ lvl, label, title }: { lvl: RuntimeLvl; label?: string; title?: string }) {
  const L = LV[lvl]
  return (
    <span title={title ?? L.hint} style={{ display: 'inline-flex', alignItems: 'center', gap: 7, height: 22, fontSize: 13.5, fontWeight: 400, color: 'var(--ink-2)', whiteSpace: 'nowrap' }}>
      <StatusGlyph kind={L.glyph} />{label ?? L.label}
    </span>
  )
}
