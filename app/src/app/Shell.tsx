// Owner: U1. Sidebar + header + outlet. Installs the hidden reset once, and tells the end of a reading (ends.ts).
import { useEffect } from 'react'
import { Outlet, useLocation, useNavigate } from 'react-router'
import { installReset } from '../state/store'
import Sidebar from './Sidebar'
import Header from './Header'
import { useShellUi } from './ui'
import { useEnds } from './ends'
import { useReadings } from './readings'
import { where } from './nav'
import { SHOW } from '../lib/truth'

export default function Shell() {
  const navigate = useNavigate()
  const loc = useLocation()
  const reconnecting = useReadings((s) => s.reconnecting)
  useEnds()

  useEffect(() => installReset((p) => {
    useShellUi.getState().setSearch(false)
    navigate(p, { replace: true })
  }), [navigate])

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

  // Each screen starts at the top; tab switches inside a project too.
  useEffect(() => { window.scrollTo(0, 0) }, [loc.pathname])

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
