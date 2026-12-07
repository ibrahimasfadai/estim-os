import type { RuntimeLvl } from '../types/bundle'
export type GlyphKind = 'check' | 'check-light' | 'half' | 'x' | 'ring' | 'ring-dark'
export const LV: Record<RuntimeLvl, { label: string; hint: string; glyph: GlyphKind; seg: string; v: string }> = {
  B:   { label: 'Står i underlaget', hint: 'Står i underlaget', glyph: 'check',       seg: 'var(--seg-B)', v: 'B' },
  R:   { label: 'Räknat ur ritning', hint: 'Räknad ur ritning eller tabell', glyph: 'check-light', seg: 'var(--seg-R)', v: 'R' },
  A:   { label: 'Inte i underlaget', hint: 'Bedömd, står inte i underlaget', glyph: 'half', seg: 'var(--seg-A)', v: 'A' },
  SM:  { label: 'Saknar mängd', hint: 'Räknas utanför totalen tills mängden finns', glyph: 'x', seg: 'var(--seg-S)', v: 'S' },
  SC:  { label: 'Mängd satt av dig', hint: 'Du har satt mängden', glyph: 'ring-dark', seg: 'var(--seg-I)', v: 'I' },
  SP:  { label: 'Förslag',     hint: 'Granska innan du använder det', glyph: 'ring', seg: 'var(--seg-A)', v: 'A' },
  EXT: { label: 'Utanför timmar', hint: 'Ingår inte i timmarna', glyph: 'ring', seg: 'var(--seg-A)', v: 'A' },
  I:   { label: 'Satt av dig', hint: 'Ändrad av dig', glyph: 'ring-dark', seg: 'var(--seg-I)', v: 'I' },
}
