import type { RuntimeLvl } from '../types/bundle'
import { origin } from '../lib/truth'
import { LV } from './level'
import { StatusGlyph } from './StatusGlyph'
/** Glyph + muted label, no background (the reference design's pill()). q: the post's effective quantity, if any. */
export function LevelChip({ lvl, q, label, title }: { lvl: RuntimeLvl; q?: number | null; label?: string; title?: string }) {
  const L = origin(lvl, q) ?? LV[lvl]
  return (
    <span title={title ?? L.hint} style={{ display: 'inline-flex', alignItems: 'center', gap: 7, height: 22, fontSize: 13.5, fontWeight: 400, color: 'var(--ink-2)', whiteSpace: 'nowrap' }}>
      <StatusGlyph kind={L.glyph} />{label ?? L.label}
    </span>
  )
}
