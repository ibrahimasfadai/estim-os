// Owner: U1. Drop zone: a dropped folder (recursive), files or a zip. One browser picker takes a folder or files, not
// both: the card opens the folder picker and "en zip" the files picker.
import { useLayoutEffect, useRef, type ChangeEvent, type DragEvent } from 'react'
import { filesFromDrop, filesFromInput, type Drop } from '../app/upload'

const HIDDEN = { position: 'absolute', width: 1, height: 1, opacity: 0, pointerEvents: 'none' } as const

export default function DropZone({ onAccepted, onStart }: { onAccepted: (d: Drop) => void; onStart?: () => void }) {
  const folder = useRef<HTMLInputElement>(null)
  const files = useRef<HTMLInputElement>(null)
  const scan = useRef(0)
  useLayoutEffect(() => () => { scan.current++ }, [])

  const take = async (get: () => Promise<Drop>) => {
    const id = ++scan.current
    const href = location.href
    onStart?.()
    const d = await get().catch(() => null)
    // Browser history changes before React unmounts the old screen.
    if (d?.files.length && scan.current === id && location.href === href) onAccepted(d)
  }
  const onDrop = (e: DragEvent) => {
    e.preventDefault()
    const dt = e.dataTransfer
    void take(() => filesFromDrop(dt))
  }
  const onPick = (e: ChangeEvent<HTMLInputElement>) => {
    const input = e.currentTarget
    const fl = input.files
    void take(() => filesFromInput(fl)).finally(() => { input.value = '' })
  }

  return (
    <>
      <input ref={folder} data-testid="drop-input" type="file" multiple {...{ webkitdirectory: '', directory: '' }} onChange={onPick} tabIndex={-1} aria-hidden style={HIDDEN} />
      <input ref={files} data-testid="drop-files" type="file" multiple onChange={onPick} tabIndex={-1} aria-hidden style={HIDDEN} />
      <div data-testid="drop-zone" className="glass" onClick={() => folder.current?.click()} onDragOver={(e) => { e.preventDefault(); e.dataTransfer.dropEffect = 'copy' }} onDrop={onDrop}
        style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 8, width: '100%', padding: '34px 24px', cursor: 'pointer', textAlign: 'center' }}>
        <button type="button" className="b" style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 8, fontSize: 15, color: 'var(--ink)' }}>
          <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M12 15V4M7.5 8.5L12 4l4.5 4.5M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3" /></svg>
          Släpp förfrågningsunderlaget här
        </button>
        <span style={{ fontSize: 13, color: 'var(--ink-2)' }}>
          Hela mappen eller <button type="button" className="b" onClick={(e) => { e.stopPropagation(); files.current?.click() }} style={{ textDecoration: 'underline', textUnderlineOffset: 3 }}>en zip</button>
        </span>
      </div>
    </>
  )
}
