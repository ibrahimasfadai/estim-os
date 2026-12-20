// Owner: U1. Layout: tab content (main) + Källpanel with splitter. Tabs are fixed file paths.
import { useEffect } from 'react'
import { useParams, Navigate } from 'react-router'
import { isProjectId } from '../projects'
import { ProjectProvider } from './context'
import ManagedReview from './ManagedReview'
import { SearchModal } from './Search'
import { ExportDialog } from './ExportDialog'
import { useShellUi } from '../app/ui'
import { useReadingOf, useReadings } from '../app/readings'
import ManagedReading from '../screens/ManagedReading'
import Reading from '../screens/Reading'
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
  const loaded = useReadings((s) => s.loaded)
  const reading = useReadingOf(id)
  const job = useReadings(s => s.list.find(r => r.id === id && r.reading.job))
  const searchOpen = useShellUi((s) => s.searchOpen)
  const setSearch = useShellUi((s) => s.setSearch)
  const exportOpen = useShellUi((s) => s.exportOpen)
  const setExport = useShellUi((s) => s.setExport)
  const setPeek = useShellUi((s) => s.setPanelPeek)
  // an empty panel opened from the header belongs to Moment and Mängdunderlag only
  useEffect(() => { if (tab !== 'moment' && tab !== 'mangder') setPeek(false) }, [tab, setPeek])
  if (!isProjectId(id)) return <Navigate to="/projekt" replace />
  if (!loaded) return <Skeleton />
  if (job?.reading.job === 'completed' && tab && tab !== 'oversikt') {
    return <ManagedReview key={job.run_id} entry={job} tab={tab} />
  }
  if (job) return <ManagedReading key={job.run_id} entry={job} />
  if (reading) return <Reading key={id} slug={id} />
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
