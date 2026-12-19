import { useEffect, useState, type CSSProperties } from 'react'

/** An <img> that fades in when loaded and disappears quietly if missing (no broken-image icon). */
export function SafeImg({ src, style, className, eager, onError }: { src: string; style?: CSSProperties; className?: string; eager?: boolean; onError?: () => void }) {
  const [st, setSt] = useState<'load' | 'ok' | 'err'>('load')
  useEffect(() => setSt('load'), [src])
  if (st === 'err') return null
  return (
    <img
      key={src}
      src={src}
      alt=""
      draggable={false}
      loading={eager ? 'eager' : 'lazy'}
      decoding="async"
      className={className}
      onLoad={() => setSt('ok')}
      onError={() => { setSt('err'); onError?.() }}
      style={{ ...style, opacity: st === 'ok' ? 1 : 0, transition: 'opacity .18s ease' }}
    />
  )
}
