import { INFO_LABEL, type KravKey } from '../../../lib/truth'
import { StatusGlyph } from '../../../ui/StatusGlyph'

export const KR_ST: Record<KravKey, string> = { kalkyl: 'Kopplad', utan: 'Ingen egen post', fraga: 'Fråga till beställaren', ej: 'Annan entreprenad', info: INFO_LABEL }

export function KravGlyph({ s }: { s: KravKey }) {
  switch (s) {
    case 'kalkyl': return <StatusGlyph kind="check" />
    case 'utan': case 'fraga': return <StatusGlyph kind="half" />
    case 'info': return <StatusGlyph kind="ring" />
    case 'ej': return <span aria-hidden style={{ display: 'inline-block', width: 9, height: 1.6, background: '#6E6D79', borderRadius: 1, flex: 'none' }} />
  }
}
