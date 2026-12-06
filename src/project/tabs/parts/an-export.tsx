/** "Exportera" button with a small menu of the bundle's export kinds. Each exporter loads on click. */
import { useEffect, useRef, useState } from 'react'
import { ChevronDown, Download, FileSpreadsheet, FileText, Loader2 } from 'lucide-react'
import { EXPORT_LABEL, type ExportKind } from '../../../export/model'
import { useProject } from '../../context'

export function ExportMenu() {
  const { b, calc, st } = useProject()
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState<ExportKind | null>(null)
  const box = useRef<HTMLDivElement>(null)
  const kinds = b.anbud.exports

  useEffect(() => {
    if (!open) return
    const onDown = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false) }
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false) }
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => { document.removeEventListener('mousedown', onDown); document.removeEventListener('keydown', onKey) }
  }, [open])

  if (!kinds.length) return null
  const label = (k: ExportKind) => (k === 'pdf' && b.copy.exportPdf ? b.copy.exportPdf : EXPORT_LABEL(k, b.anbud.title))
  const run = async (k: ExportKind) => {
    setBusy(k)
    try {
      const { runExport } = await import('../../../export')
      await runExport(k, b, calc, st)
    } finally { setBusy(null); setOpen(false) }
  }

  return (
    <div ref={box} style={{ position: 'relative' }}>
      <button type="button" className="btnp" data-testid="export-btn" aria-expanded={open} aria-haspopup="menu" onClick={() => setOpen(!open)}>
        {busy ? <Loader2 size={16} strokeWidth={1.6} className="spin" /> : <Download size={16} strokeWidth={1.6} />}
        Exportera
        <ChevronDown size={15} strokeWidth={1.6} style={{ transform: open ? 'rotate(180deg)' : 'none', transition: 'transform .15s' }} />
      </button>
      {open && (
        <div role="menu" style={{ position: 'absolute', right: 0, top: 'calc(100% + 8px)', zIndex: 30, minWidth: 320, background: '#fff', borderRadius: 14, boxShadow: '0 12px 36px rgba(16,24,40,.18), 0 0 0 1px rgba(0,0,0,.05)', padding: 6, animation: 'fadeIn .12s ease both' }}>
          {kinds.map((k) => {
            const Icon = k.startsWith('xlsx') ? FileSpreadsheet : FileText
            return (
              <button key={k} type="button" role="menuitem" className="b hovp" data-testid={`export-${k}`} disabled={!!busy} onClick={() => run(k)}
                style={{ display: 'flex', alignItems: 'center', gap: 11, width: '100%', minHeight: 44, padding: '0 12px', borderRadius: 10, fontSize: 14.5, color: 'var(--ink)' }}>
                {busy === k ? <Loader2 size={17} strokeWidth={1.6} className="spin" /> : <Icon size={17} strokeWidth={1.6} style={{ color: 'var(--ink-2)' }} />}
                {label(k)}
              </button>
            )
          })}
        </div>
      )}
    </div>
  )
}
