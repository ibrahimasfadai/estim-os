// Owner: U1. Page header: H1, status pill, Sök, Integration, Källpanel toggle; tab bar when the sidebar is collapsed.
import { useLocation, useNavigate } from 'react-router'
import { Download, PanelRight, Plug, Plus, Search } from 'lucide-react'
import { StatusGlyph } from '../ui/StatusGlyph'
import { useStore } from '../state/store'
import { doneRun, useCanEdit, useReadingOf, useReadings } from './readings'
import { PHASE } from './reading'
import { isProjectId, privateSession } from '../projects'
import { SHOW, exportLabel, screenShown, statusOf } from '../lib/truth'
import { useBundle } from './data'
import { projectTabs, where } from './nav'
import { useShellUi } from './ui'
import { SaveStatus } from './SaveStatus'
import { useCanUpload } from './me'
import { StatusPill } from './Status'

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
  const canUpload = useCanUpload()
  const reading = useReadingOf(w.kind === 'project' ? w.id : undefined)
  // until the API's list is read, a slug may be a project still being read, which has no result to load
  const loaded = useReadings((s) => s.loaded)
  const pid = w.kind === 'project' && isProjectId(w.id) && loaded && !reading ? w.id : null
  const b = useBundle(pid)
  const name = useReadings((s) => pid ? s.names[pid] : undefined)
  const canEdit = useCanEdit(pid)
  const delivered = useReadings((s) => !!pid && !!doneRun(s, pid))
  const panel = useStore((s) => s.ui.panel)
  const collapsed = useStore((s) => s.ui.sidebarCollapsed)
  const setUi = useStore((s) => s.setUi)
  const setSearch = useShellUi((s) => s.setSearch)
  const setExport = useShellUi((s) => s.setExport)
  const peek = useShellUi((s) => s.panelPeek)
  const setPeek = useShellUi((s) => s.setPanelPeek)

  if (w.kind === 'project' && !pid && !reading) return null
  if (!screenShown(w.kind)) return null // a route that does not exist, on its way to one that does

  const title = w.kind === 'list' ? 'Förfrågningar' : w.kind === 'group' ? 'Koncernöversikt' : w.kind === 'home' || w.kind === 'upload' ? 'Nytt projekt' : pid ? name || b?.meta.name || '' : reading?.name ?? ''
  const picked = !!new URLSearchParams(loc.search).get('sel')
  const panelShown = panel !== 'closed' && (picked || peek)
  // Moment and Mängdunderlag offer the panel from the header (as the reference design); elsewhere only to bring back a closed pick
  const panelTab = w.kind === 'project' && (w.tab === 'moment' || w.tab === 'mangder')
  const showPanelBtn = !!pid && w.kind === 'project' && (panelTab || (panel === 'closed' && picked))
  const togglePanel = () => { if (panelShown) { setUi({ panel: 'closed' }); setPeek(false) } else { setUi({ panel: 'open' }); setPeek(true) } }

  return (
    <header style={{ padding: '24px 28px 0' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 16, flexWrap: w.kind === 'list' ? 'wrap' : undefined }}>
        <div style={{ minWidth: 0, display: 'flex', flexWrap: 'wrap', alignItems: 'center', columnGap: 10, rowGap: 6, minHeight: 40 }}>
          {title && <h1 className="ell" style={{ margin: 0, fontSize: 30, fontWeight: 300, letterSpacing: '-0.015em', lineHeight: 1.15, color: 'var(--ink)', animation: pid ? 'fadeIn .25s ease both' : undefined }}>{title}</h1>}
          {privateSession() && w.kind === 'project' && (reading || b) ? <StatusPill id={w.id} name={title} result={!reading || reading.phase === 'done'} /> : <>
            {reading && <Pill text={PHASE[reading.phase].short} kind={reading.phase === 'done' ? 'check' : 'ring'} />}
            {pid && b && <Pill text={statusOf(b.meta)} kind={statusOf(b.meta) === 'Klar att skicka' ? 'check' : 'ring'} />}
          </>}
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flex: 'none' }}>
          {pid && !canEdit ? <span>Endast läsning</span> : SHOW.saveStatus && pid && !delivered && <SaveStatus />}
          {pid && SHOW.search && (
            <button className="btn" data-testid="search-btn" onClick={() => setSearch(true)} title="Sök (⌘K)">
              <Search size={15} strokeWidth={SW} />Sök
            </button>
          )}
          {pid && canEdit && !delivered && w.kind === 'project' && (
            <button className="btn" data-testid="export-btn" onClick={() => setExport(true)} aria-haspopup="dialog">
              {SHOW.connectors ? <Plug size={15} strokeWidth={SW} /> : <Download size={15} strokeWidth={SW} />}{exportLabel()}
            </button>
          )}
          {showPanelBtn && (
            <button className="btn" data-testid="panel-toggle" aria-pressed={panelShown} onClick={togglePanel}>
              <PanelRight size={15} strokeWidth={SW} />{panelShown ? 'Dölj källpanel' : 'Visa källpanel'}
            </button>
          )}
          {w.kind === 'list' && canUpload && (
            <button className="btnp" onClick={() => nav('/nytt')}>
              <Plus size={15} strokeWidth={2} />Nytt projekt
            </button>
          )}
        </div>
      </div>
      {pid && collapsed && w.kind === 'project' && (
        <div role="tablist" className="tabs" style={{ display: 'flex', gap: 2, marginTop: 20, overflowX: 'auto', paddingBottom: 2 }}>
          {projectTabs(b, delivered).map((t) => {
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
