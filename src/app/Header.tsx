// Owner: U1. Page header: H1, status pill, Sök, Exportera, Källpanel toggle; tab bar when the sidebar is collapsed.
import { useLocation, useNavigate } from 'react-router'
import { PanelRight, Plus, Search } from 'lucide-react'
import { ExportIcon } from '../ui/ExportIcon'
import { StatusGlyph } from '../ui/StatusGlyph'
import { useStore } from '../state/store'
import { isProjectId } from '../projects'
import { useBundle } from './data'
import { projectTabs, where } from './nav'
import { useShellUi } from './ui'
import { useUpload } from './upload'

const SW = 1.6

export function Pill({ text, kind = 'ring' }: { text: string; kind?: 'ring' | 'check' | 'half' }) {
  return (
    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8, height: 28, padding: '0 12px', borderRadius: 999, background: 'var(--chip)', fontSize: 13, color: 'var(--ink-2)', whiteSpace: 'nowrap' }}>
      <StatusGlyph kind={kind} size={9} />{text}
    </span>
  )
}

export default function Header() {
  const loc = useLocation()
  const nav = useNavigate()
  const w = where(loc.pathname)
  const pid = w.kind === 'project' && isProjectId(w.id) ? w.id : null
  const b = useBundle(pid)
  const queued = useStore((s) => s.queued)
  const panel = useStore((s) => s.ui.panel)
  const collapsed = useStore((s) => s.ui.sidebarCollapsed)
  const setUi = useStore((s) => s.setUi)
  const setSearch = useShellUi((s) => s.setSearch)
  const setExport = useShellUi((s) => s.setExport)

  const q = w.kind === 'project' && !pid ? queued.find((x) => x.id === w.id) : undefined
  if (w.kind === 'project' && !pid && !q) return null

  const title = w.kind === 'list' ? 'Aktiva projekt' : w.kind === 'home' || w.kind === 'upload' || w.kind === 'reading' ? 'Nytt projekt' : pid ? b?.meta.name ?? '' : q?.name ?? ''
  // the panel closes with its own ×; the header only offers to bring it back for the current pick
  const showPanelBtn = !!pid && w.kind === 'project' && panel === 'closed' && !!new URLSearchParams(loc.search).get('sel')

  return (
    <header style={{ padding: '24px 28px 0' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 16 }}>
        <div style={{ minWidth: 0, display: 'flex', alignItems: 'center', gap: 12, minHeight: 40 }}>
          {title ? (
            <h1 className="ell" style={{ margin: 0, fontSize: 30, fontWeight: 300, letterSpacing: '-0.015em', lineHeight: 1.15, color: 'var(--ink)', animation: pid ? 'fadeIn .25s ease both' : undefined }}>{title}</h1>
          ) : (
            <span aria-hidden style={{ display: 'block', width: 320, height: 26, borderRadius: 8, background: 'var(--chip)' }} />
          )}
          {pid && b && <Pill text={b.meta.status} kind={b.meta.status === 'Klar att skicka' ? 'check' : 'ring'} />}
          {q && <Pill text="I kö" />}
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flex: 'none' }}>
          {pid && (
            <button className="btn" data-testid="search-btn" onClick={() => setSearch(true)} title="Sök (⌘K)">
              <Search size={15} strokeWidth={SW} />Sök
            </button>
          )}
          {pid && w.kind === 'project' && (
            <button className="btn" data-testid="export-btn" onClick={() => setExport(true)} aria-haspopup="dialog">
              <ExportIcon />Exportera
            </button>
          )}
          {showPanelBtn && (
            <button className="btn" data-testid="panel-toggle" onClick={() => setUi({ panel: 'open' })}>
              <PanelRight size={15} strokeWidth={SW} />Visa källpanel
            </button>
          )}
          {w.kind === 'list' && (
            <button className="btnp" onClick={() => { useUpload.getState().setPending(null); nav('/') }}>
              <Plus size={15} strokeWidth={2} />Nytt projekt
            </button>
          )}
        </div>
      </div>
      {pid && collapsed && w.kind === 'project' && (
        <div role="tablist" className="tabs" style={{ display: 'flex', gap: 2, marginTop: 20, overflowX: 'auto', paddingBottom: 2 }}>
          {projectTabs(b).map((t) => {
            const on = w.tab === t.key
            return (
              <button key={t.key} role="tab" aria-selected={on} data-testid={`ptab-${t.key}`} className={on ? 'b' : 'b hovp'} onClick={() => nav(`/p/${pid}/${t.key}`)}
                style={{ display: 'inline-flex', alignItems: 'center', gap: 7, height: 34, padding: '0 14px', borderRadius: 999, fontSize: 14, whiteSpace: 'nowrap', flex: 'none', background: on ? 'var(--primary)' : undefined, color: on ? '#fff' : 'var(--ink-2)' }}>
                {t.label}
              </button>
            )
          })}
        </div>
      )}
    </header>
  )
}
