// Owner: U1. Sidebar + header + outlet, and tells the end of a reading (ends.ts).
import { useEffect } from 'react'
import { Outlet, useLocation } from 'react-router'
import Sidebar from './Sidebar'
import Header from './Header'
import { useShellUi } from './ui'
import { useEnds } from './ends'
import { useReadings } from './readings'
import { where } from './nav'
import { SHOW } from '../lib/truth'

export default function Shell() {
  const loc = useLocation()
  const reconnecting = useReadings((s) => s.reconnecting)
  useEnds()

  // A file dropped outside the drop zone must never make the browser open it.
  useEffect(() => {
    const stop = (e: DragEvent) => { if (e.dataTransfer?.types?.includes('Files')) e.preventDefault() }
    window.addEventListener('dragover', stop)
    window.addEventListener('drop', stop)
    return () => { window.removeEventListener('dragover', stop); window.removeEventListener('drop', stop) }
  }, [])

  // ⌘K / Ctrl+K opens search inside a project.
  const screen = where(loc.pathname).kind
  const inProject = screen === 'project'
  useEffect(() => {
    if (!inProject || !SHOW.search) return
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === 'k') { e.preventDefault(); useShellUi.getState().setSearch(true) }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [inProject])

  // Each screen starts at the top, tab switches inside a project too, but a way back opens where it left off.
  const backY = (loc.state as { y?: number } | null)?.y ?? 0
  useEffect(() => { window.scrollTo(0, backY) }, [loc.pathname]) // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div style={{ display: 'flex', minHeight: '100vh', background: 'var(--bg)' }}>
      <Sidebar />
      <div style={{ flex: '1 1 0', minWidth: 0, display: 'flex', flexDirection: 'column' }}>
        <Header />
        {reconnecting && (inProject || screen === 'list') ? (
          <p role="status" data-testid="projects-reconnecting" style={{ margin: 0, padding: '40px 28px', textAlign: 'center', fontSize: 14, color: 'var(--ink-2)' }}>Projekten kunde inte hämtas.</p>
        ) : <Outlet />}
      </div>
    </div>
  )
}
