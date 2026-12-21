import type { RuntimeLvl } from '../types/bundle'
export type GlyphKind = 'check' | 'check-light' | 'half' | 'x' | 'ring' | 'ring-dark'
export const LV: Record<RuntimeLvl, { label: string; hint: string; glyph: GlyphKind; seg: string; v: string }> = {
  B:   { label: 'Står i underlaget', hint: 'Antalet står i underlaget', glyph: 'check',       seg: 'var(--seg-B)', v: 'B' },
  R:   { label: 'Räknat ur ritning', hint: 'Räknat ur lägenhetslista eller ritning', glyph: 'check-light', seg: 'var(--seg-R)', v: 'R' },
  A:   { label: 'Inte i underlaget', hint: 'Antagen av estim', glyph: 'half', seg: 'var(--seg-A)', v: 'A' },
  SM:  { label: 'Saknar mängd', hint: 'Kan inte räknas ur underlaget, fyll i', glyph: 'x', seg: 'var(--seg-S)', v: 'S' },
  SC:  { label: 'Satt av dig', hint: 'Mängden är bekräftad eller ändrad av dig', glyph: 'ring-dark', seg: 'var(--seg-I)', v: 'I' },
  SP:  { label: 'Förslag',     hint: 'Granska innan du använder det', glyph: 'ring', seg: 'var(--seg-A)', v: 'A' },
  EXT: { label: 'Utanför timmar', hint: 'Ingår inte i timmarna', glyph: 'ring', seg: 'var(--seg-A)', v: 'A' },
  I:   { label: 'Satt av dig', hint: 'Mängden är bekräftad eller ändrad av dig', glyph: 'ring-dark', seg: 'var(--seg-I)', v: 'I' },
}
