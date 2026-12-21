import type { RuntimeLvl } from '../types/bundle'
import { origin } from '../lib/truth'
import { LV } from './level'
import { StatusGlyph } from './StatusGlyph'
/** Glyph + muted label, no background (the reference design's pill()). q: the post's effective quantity, if any;
 * colleague: someone else made the post's last correction (lib/truth.ts byColleague). */
export function LevelChip({ lvl, q, label, title, colleague }: { lvl: RuntimeLvl; q?: number | null; label?: string; title?: string; colleague?: boolean }) {
  const L = origin(lvl, q, undefined, colleague) ?? LV[lvl]
  return (
    <span title={title ?? L.hint} style={{ display: 'inline-flex', alignItems: 'center', gap: 7, height: 22, fontSize: 13.5, fontWeight: 400, color: 'var(--ink-2)', whiteSpace: 'nowrap' }}>
      <StatusGlyph kind={L.glyph} />{label ?? L.label}
    </span>
  )
}
