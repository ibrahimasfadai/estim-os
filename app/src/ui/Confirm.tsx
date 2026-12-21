// The reference design's one question before an act that cannot be undone: a rose mark, the question, what goes, and
// Avbryt beside a rose button that repeats the act. It opens over the whole page, wherever it is rendered.
import { createPortal } from 'react-dom'
import type { LucideIcon } from 'lucide-react'

interface Props {
  Icon: LucideIcon
  title: string
  body: string
  act: string
  busy?: boolean
  why?: string
  onCancel: () => void
  onConfirm: () => void
}

export function Confirm({ Icon, title, body, act, busy, why, onCancel, onConfirm }: Props) {
  return createPortal(
    <div onClick={onCancel} onKeyDown={(e) => { if (e.key === 'Escape') onCancel() }}
      style={{ position: 'fixed', inset: 0, zIndex: 70, background: 'rgba(23,22,43,.28)', backdropFilter: 'blur(4px)', display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 24, animation: 'fadeIn .15s ease both' }}>
      <div role="alertdialog" aria-modal="true" aria-labelledby="confirm-title" aria-describedby="confirm-body" data-testid="confirm" onClick={(e) => e.stopPropagation()}
        style={{ width: '100%', maxWidth: 420, background: '#fff', borderRadius: 18, padding: '26px 26px 22px', boxShadow: '0 24px 64px rgba(16,24,40,.22)' }}>
        <span style={{ width: 36, height: 36, borderRadius: '50%', background: 'var(--danger-bg)', color: 'var(--danger)', display: 'flex', alignItems: 'center', justifyContent: 'center', marginBottom: 16 }}><Icon size={17} strokeWidth={1.7} /></span>
        <h2 id="confirm-title" style={{ margin: 0, fontSize: 17, fontWeight: 500, color: 'var(--ink)', overflowWrap: 'anywhere' }}>{title}</h2>
        <p id="confirm-body" style={{ margin: '8px 0 0', fontSize: 14, lineHeight: 1.55, color: 'var(--ink-2)' }}>{body}</p>
        {why && <p role="alert" data-testid="confirm-why" style={{ margin: '10px 0 0', fontSize: 14, lineHeight: 1.55, color: 'var(--danger)' }}>{why}</p>}
        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8, marginTop: 22, flexWrap: 'wrap' }}>
          <button type="button" className="btn" autoFocus onClick={onCancel} style={{ height: 38 }}>Avbryt</button>
          <button type="button" className="b" data-testid="confirm-act" disabled={busy} onClick={onConfirm}
            style={{ height: 38, padding: '0 18px', borderRadius: 999, background: 'var(--danger)', color: '#fff', fontSize: 14, fontWeight: 500, opacity: busy ? 0.45 : 1, cursor: busy ? 'default' : 'pointer' }}>{act}</button>
        </div>
      </div>
    </div>,
    document.body,
  )
}
