import type { KravKey } from '../../../lib/truth'
import { StatusGlyph } from '../../../ui/StatusGlyph'

export const KR_ST: Record<KravKey, { label: string; hint: string; bar: string }> = {
  kalkyl: { label: 'Kopplad', hint: 'har en post i kalkylen', bar: 'rgba(23,22,43,.72)' },
  utan: { label: 'Utan post', hint: 'blir en fråga till beställaren', bar: '#D6BFA0' },
  fraga: { label: 'Fråga till beställaren', hint: 'har poster i kalkylen men är en fråga till beställaren', bar: '#D6BFA0' },
  ej: { label: 'Annan entreprenad', hint: 'annan entreprenad', bar: 'rgba(23,22,43,.34)' },
  info: { label: 'Utan kostnad', hint: 'information, ingen kostnad', bar: 'rgba(23,22,43,.10)' },
}

export function KravGlyph({ s }: { s: KravKey }) {
  switch (s) {
    case 'kalkyl': return <StatusGlyph kind="check" />
    case 'utan': case 'fraga': return <StatusGlyph kind="half" />
    case 'info': return <StatusGlyph kind="ring" />
    case 'ej': return <span aria-hidden style={{ display: 'inline-block', width: 9, height: 1.6, background: '#6E6D79', borderRadius: 1, flex: 'none' }} />
  }
}
