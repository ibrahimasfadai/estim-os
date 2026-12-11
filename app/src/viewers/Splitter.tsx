/** Horizontal splitter between the context card and the source viewer. value = viewer share (0.25–0.85). */
import type { RefObject } from 'react'

// the default leaves the page 300 px of a 1280×720 screen, with the quote above it
export const SPLIT_MIN = 0.25, SPLIT_MAX = 0.85, SPLIT_DEFAULT = 0.74
const clamp = (f: number) => Math.round(Math.min(SPLIT_MAX, Math.max(SPLIT_MIN, f)) * 1000) / 1000

export function Splitter({ value, onChange, col }: { value: number; onChange: (v: number) => void; col: RefObject<HTMLElement | null> }) {
  const down = (e: React.PointerEvent) => {
    const el = col.current
    if (!el) return
    e.preventDefault()
    const rc = el.getBoundingClientRect()
    const mv = (ev: PointerEvent) => onChange(clamp((rc.bottom - ev.clientY) / rc.height))
    const up = () => { window.removeEventListener('pointermove', mv); window.removeEventListener('pointerup', up); window.removeEventListener('pointercancel', up); document.body.style.cursor = '' }
    document.body.style.cursor = 'row-resize'
    window.addEventListener('pointermove', mv)
    window.addEventListener('pointerup', up)
    window.addEventListener('pointercancel', up)
  }
  const key = (e: React.KeyboardEvent) => {
    if (e.key === 'ArrowUp') { e.preventDefault(); onChange(clamp(value + 0.05)) }
    else if (e.key === 'ArrowDown') { e.preventDefault(); onChange(clamp(value - 0.05)) }
    else if (e.key === 'Home') { e.preventDefault(); onChange(SPLIT_DEFAULT) }
  }
  return (
    <div role="separator" aria-orientation="horizontal" aria-label="Dra för att ändra höjden på dokumentvisaren" aria-valuemin={25} aria-valuemax={85} aria-valuenow={Math.round(value * 100)} tabIndex={0}
      onPointerDown={down} onKeyDown={key} onDoubleClick={() => onChange(SPLIT_DEFAULT)}
      style={{ flex: 'none', height: 18, margin: '0 -18px', display: 'flex', alignItems: 'center', justifyContent: 'center', cursor: 'row-resize', touchAction: 'none', borderTop: '1px solid var(--head)', outlineOffset: -2 }}>
      <span style={{ width: 44, height: 4, borderRadius: 999, background: 'rgba(0,0,0,.18)' }} />
    </div>
  )
}
