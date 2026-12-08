// Owner: U1. Drop zone: a dropped folder (recursive), files or a zip; click opens a folder picker.
import { useRef, useState, type DragEvent } from 'react'
import { Upload } from 'lucide-react'
import { acceptDrop, filesFromDrop, filesFromInput, type Pending } from '../app/upload'

export default function DropZone({ onAccepted }: { onAccepted: (p: Pending) => void }) {
  const input = useRef<HTMLInputElement>(null)
  const [over, setOver] = useState(false)
  const [busy, setBusy] = useState(false)
  const depth = useRef(0)

  const take = async (get: () => Promise<Awaited<ReturnType<typeof filesFromDrop>>>) => {
    setBusy(true)
    try {
      const p = await acceptDrop(await get())
      if (p) onAccepted(p)
    } finally { setBusy(false) }
  }
  const onDrop = (e: DragEvent) => {
    e.preventDefault()
    depth.current = 0
    setOver(false)
    const dt = e.dataTransfer
    take(() => filesFromDrop(dt))
  }

  return (
    <label
      data-testid="drop-zone"
      className="glass"
      onDragEnter={(e) => { e.preventDefault(); depth.current++; setOver(true) }}
      onDragOver={(e) => { e.preventDefault(); e.dataTransfer.dropEffect = 'copy' }}
      onDragLeave={() => { depth.current = Math.max(0, depth.current - 1); if (!depth.current) setOver(false) }}
      onDrop={onDrop}
      style={{
        position: 'relative', display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 8, width: '100%', padding: '36px 24px', cursor: 'pointer', textAlign: 'center',
        borderColor: over ? 'var(--ink-2)' : undefined, background: over ? 'var(--soft)' : undefined, transition: 'background .15s, border-color .15s',
      }}
    >
      <input
        ref={input}
        data-testid="drop-input"
        type="file"
        multiple
        {...{ webkitdirectory: '', directory: '' }}
        onChange={(e) => { const fl = e.currentTarget.files; take(() => filesFromInput(fl)).finally(() => { if (input.current) input.current.value = '' }) }}
        style={{ position: 'absolute', width: 1, height: 1, opacity: 0, pointerEvents: 'none' }}
      />
      {busy
        ? <span className="spin" aria-hidden style={{ width: 22, height: 22, borderRadius: '50%', boxShadow: 'inset 0 0 0 1.8px rgba(23,22,43,.12)', borderTop: '1.8px solid var(--ink)' }} />
        : <Upload size={24} strokeWidth={1.6} color="var(--ink)" style={{ transform: over ? 'translateY(-2px)' : undefined, transition: 'transform .15s' }} />}
      <span style={{ fontSize: 16, color: 'var(--ink)', marginTop: 2 }}>Släpp förfrågningsunderlaget här</span>
      <span style={{ fontSize: 13.5, color: 'var(--ink-2)' }}>Hela mappen eller en zip</span>
    </label>
  )
}
