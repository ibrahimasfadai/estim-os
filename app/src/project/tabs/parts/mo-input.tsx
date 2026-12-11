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
  const [draft, setDraft] = useState<string | null>(null)
  const ref = useRef<HTMLInputElement>(null)
  useEffect(() => { if (document.activeElement !== ref.current) setDraft(null) }, [shown])
  const commit = () => {
    if (draft == null) return
    const v = parseNum(draft)
    setDraft(null)
    if (draft.trim() === '') onCommit(null)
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
