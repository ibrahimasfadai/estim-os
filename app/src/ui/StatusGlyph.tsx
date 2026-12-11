import type { CSSProperties } from 'react'
import type { GlyphKind } from './level'
/** Pure-CSS status markers from the reference design (dotC). Not icons. */
export function StatusGlyph({ kind, size = 9 }: { kind: GlyphKind; size?: number }) {
  const base: CSSProperties = { display: 'inline-block', flex: 'none', width: size, height: size }
  switch (kind) {
    case 'check':
    case 'check-light':
      return <span aria-hidden style={{ ...base, height: Math.round(size * 0.55), borderLeft: `1.6px solid ${kind === 'check' ? '#5E8A70' : '#A5B7AA'}`, borderBottom: `1.6px solid ${kind === 'check' ? '#5E8A70' : '#A5B7AA'}`, transform: 'rotate(-45deg) translateY(-2px)' }} />
    case 'half':
      return <span aria-hidden style={{ ...base, borderRadius: '50%', boxShadow: 'inset 0 0 0 1.5px #B89A70', background: 'linear-gradient(90deg,#B89A70 50%,transparent 50%)' }} />
    case 'x':
      return <span aria-hidden style={{ ...base, background: 'linear-gradient(45deg,transparent 41%,#B9705F 41% 59%,transparent 59%),linear-gradient(-45deg,transparent 41%,#B9705F 41% 59%,transparent 59%)' }} />
    case 'ring':
      return <span aria-hidden style={{ ...base, width: size - 2, height: size - 2, borderRadius: '50%', boxShadow: 'inset 0 0 0 1.5px #B4B4B4' }} />
    case 'ring-dark':
      return <span aria-hidden style={{ ...base, width: size - 1, height: size - 1, borderRadius: '50%', boxShadow: 'inset 0 0 0 1.5px #4A4870', background: '#4A4870' }} />
  }
}
