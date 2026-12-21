import type { KravKey } from '../../../lib/truth'
import { StatusGlyph } from '../../../ui/StatusGlyph'

/** A requirement's status on Leveranskrav, in the reference design's words (map §10): linked to a post or a
 * question, or no post of its own, whoever's the row is and whether the reading set it aside. */
export const KR_ST: Record<KravKey, string> = { kalkyl: 'Kopplad till kalkylen', fraga: 'Kopplad till kalkylen', utan: 'Ingen egen post', ej: 'Ingen egen post', info: 'Ingen egen post' }

export const KravGlyph = ({ s }: { s: KravKey }) => <StatusGlyph kind={s === 'kalkyl' || s === 'fraga' ? 'check' : 'half'} />
