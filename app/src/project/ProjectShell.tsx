// Owner: U1. Layout: tab content (main) + Källpanel with splitter. Tabs are fixed file paths.
import { useEffect } from 'react'
import { useNavigate, useParams, Navigate } from 'react-router'
import { isProjectId } from '../projects'
import { ProjectProvider } from './context'
import { SearchModal } from './Search'
import { ExportDialog } from './ExportDialog'
import { useShellUi } from '../app/ui'
import { useStore } from '../state/store'
import { fmtDate } from '../lib/format'
import { filesWord } from '../app/upload'
import Oversikt from './tabs/Oversikt'
import Moment from './tabs/Moment'
import Installningar from './tabs/Installningar'
import Underlag from './tabs/Underlag'
import Krav from './tabs/Krav'
import Mangder from './tabs/Mangder'
import Inkop from './tabs/Inkop'
import Anbud from './tabs/Anbud'
import Kallpanel from './Kallpanel/Kallpanel'
import { SHOW, tabShown } from '../lib/truth'

export const TABS = { oversikt: Oversikt, underlag: Underlag, krav: Krav, moment: Moment, inkop: Inkop, mangder: Mangder, anbud: Anbud, installningar: Installningar } as const
export type TabKey = keyof typeof TABS

export default function ProjectShell() {
  const { id, tab } = useParams()
  const queued = useStore((s) => s.queued.find((q) => q.id === id))
  const searchOpen = useShellUi((s) => s.searchOpen)
  const setSearch = useShellUi((s) => s.setSearch)
  const exportOpen = useShellUi((s) => s.exportOpen)
  const setExport = useShellUi((s) => s.setExport)
  const setPeek = useShellUi((s) => s.setPanelPeek)
  // an empty panel opened from the header belongs to Moment and Mängdunderlag only
  useEffect(() => { if (tab !== 'moment' && tab !== 'mangder') setPeek(false) }, [tab, setPeek])
  if (queued) return <QueuedCard id={queued.id} name={queued.name} files={queued.files} at={queued.at} />
  if (!isProjectId(id)) return <Navigate to="/projekt" replace />
  if (!tab || !(tab in TABS) || !tabShown(tab)) return <Navigate to={`/p/${id}/oversikt`} replace />
  const T = TABS[tab as TabKey]
  return (
    <ProjectProvider id={id} fallback={<Skeleton />}>
      <div style={{ display: 'flex', alignItems: 'flex-start', flex: 1, minWidth: 0 }}>
        <div key={tab} style={{ flex: '999 1 760px', minWidth: 0, animation: 'fadeIn .18s ease both' }}><T /></div>
        <Kallpanel />
      </div>
      {SHOW.search && <SearchModal open={searchOpen} onClose={() => setSearch(false)} />}
      <ExportDialog open={exportOpen} onClose={() => setExport(false)} />
    </ProjectProvider>
  )
}

/** Quiet loading state while the project chunk and manifest arrive. No text. */
function Skeleton() {
  const bar = (w: number | string, h: number, mt = 0) => <span style={{ display: 'block', width: w, height: h, borderRadius: 8, background: 'var(--soft)', marginTop: mt }} />
  return (
    <div aria-busy="true" style={{ padding: '22px 28px 64px', animation: 'fadeIn .4s ease .15s both' }}>
      <div style={{ display: 'grid', gridTemplateColumns: '1.4fr 1fr', gap: 16, maxWidth: 1200 }}>
        <div className="card soft" style={{ padding: '28px 32px', height: 260 }}>{bar('40%', 14)}{bar('55%', 64, 24)}{bar('100%', 10, 36)}{bar('70%', 10, 14)}</div>
        <div className="card soft" style={{ padding: '28px 32px', height: 260 }}>{bar('50%', 14)}{bar('35%', 48, 24)}{bar('80%', 10, 36)}</div>
      </div>
      <div className="card soft" style={{ padding: '24px 28px', marginTop: 20, maxWidth: 1200, height: 280 }}>{bar('30%', 14)}{bar('100%', 18, 26)}{bar('100%', 18, 14)}{bar('100%', 18, 14)}{bar('100%', 18, 14)}</div>
    </div>
  )
}

/** A dropped folder that is not a known project: calm status, can be removed. */
function QueuedCard({ id, name, files, at }: { id: string; name: string; files: number; at: string }) {
  const nav = useNavigate()
  const unqueue = useStore((s) => s.unqueue)
  const d = new Date(at)
  const time = `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
  return (
    <div style={{ padding: '22px 28px 64px' }}>
      <div className="card" style={{ padding: '28px 30px', maxWidth: 720, animation: 'fadeIn .2s ease both' }}>
        <div style={{ display: 'flex', gap: 16, alignItems: 'flex-start' }}>
          <span style={{ width: 36, height: 36, borderRadius: '50%', flex: 'none', display: 'flex', alignItems: 'center', justifyContent: 'center', background: 'var(--soft)' }}>
            <span className="spin" aria-hidden style={{ width: 15, height: 15, borderRadius: '50%', boxShadow: 'inset 0 0 0 1.6px rgba(23,22,43,.12)', borderTop: '1.6px solid var(--ink)' }} />
          </span>
          <div style={{ minWidth: 0 }}>
            <div style={{ fontSize: 17, fontWeight: 500 }}>Underlaget läses in</div>
            <div className="num" style={{ fontSize: 13.5, color: 'var(--ink-2)', marginTop: 12 }}>{name} · {filesWord(files)} · uppladdat {fmtDate(at.slice(0, 10), false)} kl. {time}</div>
            <div style={{ display: 'flex', gap: 8, marginTop: 20 }}>
              <button className="btn" onClick={() => nav('/projekt')}>Till aktiva projekt</button>
              <button className="btn" onClick={() => { unqueue(id); nav('/projekt', { replace: true }) }}>Ta bort ur listan</button>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
