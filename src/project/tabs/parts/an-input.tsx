/** Anbud form input. Numbers get Swedish thousands spacing while typing, with the caret kept in place. */
import { useLayoutEffect, useRef } from 'react'
import type { AnbudField } from '../../../types/bundle'
import { fmtTyped } from '../../../export/model'

const SIG = /[\d,]/
const sigCount = (s: string, end: number) => { let n = 0; for (let i = 0; i < end && i < s.length; i++) if (SIG.test(s[i])) n++; return n }
const posOf = (s: string, n: number) => { if (n <= 0) return 0; let k = 0; for (let i = 0; i < s.length; i++) if (SIG.test(s[i]) && ++k === n) return i + 1; return s.length }

export function AnInput({ f, value, onChange }: { f: AnbudField; value: string; onChange: (v: string) => void }) {
  const ref = useRef<HTMLInputElement>(null)
  const caret = useRef<number | null>(null)
  const numeric = f.kind === 'price' || f.kind === 'number' || f.kind === 'pct'
  const unit = f.unit ?? (f.kind === 'price' ? 'kr' : f.kind === 'pct' ? '%' : '')

  useLayoutEffect(() => {
    if (caret.current != null && ref.current && document.activeElement === ref.current) {
      ref.current.setSelectionRange(caret.current, caret.current)
      caret.current = null
    }
  })

  const handle = (raw: string, sel: number | null) => {
    if (!numeric) { onChange(raw); return }
    const cleaned = raw.replace(/\./g, ',').replace(/[^\d,\s\u00A0\u202F]/g, '')
    const firstComma = cleaned.indexOf(',')
    const oneComma = firstComma < 0 ? cleaned : cleaned.slice(0, firstComma + 1) + cleaned.slice(firstComma + 1).replace(/,/g, '')
    const next = fmtTyped(oneComma, f.kind)
    caret.current = posOf(next, sigCount(raw.replace(/\./g, ','), sel ?? raw.length))
    onChange(next)
  }

  return (
    <span style={{ position: 'relative', display: 'block', width: '100%' }}>
      <input
        ref={ref}
        id={`anb-${f.id}`}
        data-testid={`anbud-field-${f.id}`}
        className="in num"
        type="text"
        inputMode={numeric ? 'decimal' : f.id.includes('post') ? 'email' : 'text'}
        autoComplete="off"
        spellCheck={false}
        aria-label={f.label}
        value={value}
        onChange={(e) => handle(e.target.value, e.target.selectionStart)}
        style={{
          width: '100%', height: 40, fontSize: 15, textAlign: numeric ? 'right' : 'left',
          paddingRight: unit ? 14 + unit.length * 8.5 + 8 : 12, background: value ? '#fff' : '#FFFEFA',
          fontWeight: value && numeric ? 500 : 400,
        }}
      />
      {unit && <span aria-hidden style={{ position: 'absolute', right: 13, top: 0, height: 40, display: 'flex', alignItems: 'center', fontSize: 13.5, color: 'var(--ink-2)', pointerEvents: 'none' }}>{unit}</span>}
    </span>
  )
}
