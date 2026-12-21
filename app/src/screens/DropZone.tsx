// Owner: U1. Drop zone: a dropped folder (recursive), files or a zip. One browser picker takes a folder or files, not
// both, so each has its own button.
import { useLayoutEffect, useRef, useState, type ChangeEvent, type DragEvent } from 'react'
import { Upload } from 'lucide-react'
import { filesFromDrop, filesFromInput, type Drop } from '../app/upload'

const HIDDEN = { position: 'absolute', width: 1, height: 1, opacity: 0, pointerEvents: 'none' } as const

export default function DropZone({ onStart, onAccepted }: { onStart?: () => void; onAccepted: (d: Drop) => void }) {
  const folder = useRef<HTMLInputElement>(null)
  const files = useRef<HTMLInputElement>(null)
  const [over, setOver] = useState(false)
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const depth = useRef(0)
  const scan = useRef(0)
  useLayoutEffect(() => () => { scan.current++ }, [])

  const take = async (get: () => Promise<Drop>) => {
    const id = ++scan.current
    const href = location.href
    onStart?.()
    setBusy(true)
    setProblem('')
    try {
      const d = await get()
      // Browser history changes before React unmounts the old screen.
      if (scan.current !== id || location.href !== href) return
      if (d.files.length) onAccepted(d)
      else setProblem('Inga filer hittades. Välj en annan mapp eller fil.')
    } catch {
      if (scan.current === id) setProblem('Alla filer gick inte att öppna. Välj underlaget igen.')
    } finally { if (scan.current === id) setBusy(false) }
  }
  const onDrop = (e: DragEvent) => {
    e.preventDefault()
    depth.current = 0
    setOver(false)
    const dt = e.dataTransfer
    take(() => filesFromDrop(dt))
  }
  const onPick = (e: ChangeEvent<HTMLInputElement>) => {
    const input = e.currentTarget
    const fl = input.files
    take(() => filesFromInput(fl)).finally(() => { input.value = '' })
  }

  return (
    <div
      data-testid="drop-zone"
      className="glass"
      onDragEnter={(e) => { e.preventDefault(); depth.current++; setOver(true) }}
      onDragOver={(e) => { e.preventDefault(); e.dataTransfer.dropEffect = 'copy' }}
      onDragLeave={() => { depth.current = Math.max(0, depth.current - 1); if (!depth.current) setOver(false) }}
      onDrop={onDrop}
      style={{
        position: 'relative', display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 8, width: '100%', padding: '36px 24px', textAlign: 'center',
        borderColor: over ? 'var(--ink-2)' : undefined, background: over ? 'var(--soft)' : undefined, transition: 'background .15s, border-color .15s',
      }}
    >
      <input ref={folder} data-testid="drop-input" type="file" multiple {...{ webkitdirectory: '', directory: '' }} onChange={onPick} tabIndex={-1} aria-hidden style={HIDDEN} />
      <input ref={files} data-testid="drop-files" type="file" multiple onChange={onPick} tabIndex={-1} aria-hidden style={HIDDEN} />
      {problem && <span role="alert" style={{ color: 'var(--danger)' }}>{problem}</span>}
      {busy
        ? <span className="spin" aria-hidden style={{ width: 22, height: 22, borderRadius: '50%', boxShadow: 'inset 0 0 0 1.8px rgba(23,22,43,.12)', borderTop: '1.8px solid var(--ink)' }} />
        : <Upload size={24} strokeWidth={1.6} color="var(--ink)" style={{ transform: over ? 'translateY(-2px)' : undefined, transition: 'transform .15s' }} />}
      <span style={{ fontSize: 16, color: 'var(--ink)', marginTop: 2 }}>Släpp förfrågningsunderlaget här</span>
      <span style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'center', gap: 8, marginTop: 10 }}>
        <button type="button" className="btn" disabled={busy} onClick={() => folder.current?.click()}>Välj mapp</button>
        <button type="button" className="btn" disabled={busy} onClick={() => files.current?.click()}>Välj filer eller zip</button>
      </span>
    </div>
  )
}
