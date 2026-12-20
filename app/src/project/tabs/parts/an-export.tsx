/** Anbud: the client's own Excel form (only for bundles that ship one, e.g. Kolven). The rest lives in Exportera. */
import { useState } from 'react'
import { FileSpreadsheet, Loader2 } from 'lucide-react'
import { useCanEdit } from '../../../app/readings'
import { useProject } from '../../context'

export function FormExport() {
  const { id, b, calc, st } = useProject()
  const [busy, setBusy] = useState(false)
  if (!useCanEdit(id) || !b.anbud.exports.includes('xlsx-form')) return null
  const run = async () => {
    setBusy(true)
    try {
      const { runExport } = await import('../../../export')
      await runExport('xlsx-form', b, calc, st)
    } finally { setBusy(false) }
  }
  return (
    <button type="button" className="btn" data-testid="export-xlsx-form" disabled={busy} onClick={run}>
      {busy ? <Loader2 size={15} strokeWidth={1.6} className="spin" /> : <FileSpreadsheet size={15} strokeWidth={1.6} />}
      Anbudsformulär (Excel)
    </button>
  )
}
