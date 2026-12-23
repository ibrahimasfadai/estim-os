import type { RuntimeLvl } from '../types/bundle'
import { origin, type Origin } from '../lib/truth'
import { LV } from './level'
import { StatusGlyph } from './StatusGlyph'
/** The levels whose glyph says which one it is without its words. The others keep them: Räknat ur ritning is the check of
 * Står i underlaget in a lighter shade, a colleague's mark is one's own, and Förslag and Utanför timmar share a ring. */
const ALONE: Origin[] = [LV.B, LV.A, LV.SM, LV.I, LV.SC]
/** Glyph + muted label, no background (the reference design's pill()). q: the post's effective quantity, if any;
 * colleague: someone else made the post's last correction (lib/truth.ts byColleague). bare: in a list, where the words
 * would stand on every row, a glyph of ALONE has them as its title and its accessible name. */
export function LevelChip({ lvl, q, label, title, colleague, bare }: { lvl: RuntimeLvl; q?: number | null; label?: string; title?: string; colleague?: boolean; bare?: boolean }) {
  const L = origin(lvl, q, colleague) ?? LV[lvl]
  if (bare && ALONE.includes(L)) return <span role="img" aria-label={L.label} title={L.label} style={{ display: 'inline-flex', alignItems: 'center', width: 22, height: 22 }}><StatusGlyph kind={L.glyph} /></span>
  return (
    <span title={title ?? L.hint} style={{ display: 'inline-flex', alignItems: 'center', gap: 7, height: 22, fontSize: 13.5, fontWeight: 400, color: 'var(--ink-2)', whiteSpace: 'nowrap' }}>
      <StatusGlyph kind={L.glyph} />{label ?? L.label}
    </span>
  )
}
