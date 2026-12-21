// Owner: U2. Numeric input that takes Swedish decimals and commits on Enter or blur.
import { useEffect, useRef, useState, type CSSProperties } from 'react'
import { parseNum } from './ov-shared'

export function NumInput({ value, onCommit, format, width = 84, testId, label, placeholder, missing, suffix, style }: {
  value: number | null
  onCommit: (v: number | null) => void
  format: (v: number) => string
  width?: number
  testId?: string
  label: string
  placeholder?: string
  missing?: boolean
  suffix?: string
  style?: CSSProperties
}) {
  const shown = value == null ? '' : format(value)
  const [draft, show] = useState<string | null>(null)
  const ref = useRef<HTMLInputElement>(null)
  // Enter and Escape blur the field, and its blur handler runs before React renders the cleared draft: the typed text
  // lives in a ref, so Enter saves once and Escape saves nothing.
  const typed = useRef<string | null>(null)
  const setDraft = (text: string | null) => { typed.current = text; show(text) }
  useEffect(() => { if (document.activeElement !== ref.current) { typed.current = null; show(null) } }, [shown])
  const commit = () => {
    const text = typed.current
    if (text == null) return
    setDraft(null)
    // focus fills the field with the figure it shows; leaving it as it was changes nothing
    if (text === shown) return
    const v = parseNum(text)
    if (text.trim() === '') onCommit(null)
    else if (v != null) onCommit(v)
  }
  return (
    <span style={{ display: 'inline-flex', alignItems: 'center', gap: suffix && suffix.length === 1 ? 4 : 6 }} onClick={(e) => e.stopPropagation()}>
      <input
        ref={ref}
        className="in num"
        type="text"
        inputMode="decimal"
        aria-label={label}
        data-testid={testId}
        value={draft ?? shown}
        placeholder={placeholder}
        onChange={(e) => setDraft(e.target.value)}
        onFocus={(e) => { setDraft(shown); requestAnimationFrame(() => e.target.select()) }}
        onBlur={commit}
        onKeyDown={(e) => {
          e.stopPropagation()
          if (e.key === 'Enter') { commit(); (e.target as HTMLInputElement).blur() }
          if (e.key === 'Escape') { setDraft(null); (e.target as HTMLInputElement).blur() }
        }}
        style={{ width, height: 32, padding: width < 50 ? '0 6px' : '0 9px', textAlign: 'right', fontSize: 13.5, borderRadius: 10, ...(missing ? { borderColor: 'transparent', boxShadow: 'inset 0 0 0 1.5px #D39484', background: '#FBF7F5' } : {}), ...style }}
      />
      {suffix && <span style={{ fontSize: 13, color: 'var(--ink-2)', minWidth: suffix.length === 1 ? 0 : 14 }}>{suffix}</span>}
    </span>
  )
}
