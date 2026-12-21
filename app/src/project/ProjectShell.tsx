// Owner: U1. Layout: tab content (main) + Källpanel with splitter. Tabs are fixed file paths.
import { useEffect, useLayoutEffect, useState, type ReactNode } from 'react'
import { useParams, Navigate } from 'react-router'
import { isProjectId } from '../projects'
import type { ProjectId } from '../types/bundle'
import { ProjectProvider } from './context'
import { SearchModal } from './Search'
import { ExportDialog } from './ExportDialog'
import { useShellUi } from '../app/ui'
import { doneRun, openedKey, useReadingOf, useReadings } from '../app/readings'
import ManagedReading, { type Entry } from '../screens/ManagedReading'
import Reading from '../screens/Reading'
import Oversikt from './tabs/Oversikt'
import Moment from './tabs/Moment'
import Installningar from './tabs/Installningar'
import Underlag from './tabs/Underlag'
import Krav from './tabs/Krav'
import Mangder from './tabs/Mangder'
import Inkop from './tabs/Inkop'
import Anbud from './tabs/Anbud'
import Komplettera from './tabs/Komplettera'
import Fragor from './tabs/Fragor'
import Kallpanel from './Kallpanel/Kallpanel'
import { SHOW } from '../lib/truth'
import { PANEL_TABS, tabOpen } from '../app/nav'

export const TABS = { oversikt: Oversikt, underlag: Underlag, krav: Krav, moment: Moment, inkop: Inkop, mangder: Mangder, anbud: Anbud, fragor: Fragor, installningar: Installningar, komplettera: Komplettera } as const
export type TabKey = keyof typeof TABS

export default function ProjectShell() {
  const { id, tab } = useParams()
  const loaded = useReadings((s) => s.loaded)
  const reading = useReadingOf(id)
  const job = useReadings(s => s.list.find(r => r.id === id && r.reading.job))
  const done = useReadings(s => id ? doneRun(s, id) : undefined)
  const setPeek = useShellUi((s) => s.setPanelPeek)
  // an empty panel opened from the header belongs to the tabs that offer it
  useEffect(() => { if (!PANEL_TABS.includes(tab ?? '')) setPeek(false) }, [tab, setPeek])
  if (!isProjectId(id)) return <Navigate to="/projekt" replace />
  if (!loaded) return <Skeleton />
  if (job && !done) return <ManagedReading key={job.run_id} entry={job} />
  if (done) {
    return <Summary key={`${id}:${done}`} entry={job ?? { id, run_id: done, reading: { job: 'completed', running: false, reason: null, end: null } }} tab={tab}>
      <Tab id={id} tab={tab} />
    </Summary>
  }
  if (reading) return <Reading key={id} slug={id} />
  return <Tab id={id} tab={tab} />
}

/** A private reading shows what it read once, as it ends or on the first open after (D52), until the estimator opens
 * the estimate or another tab; every later open and every return lands on the tab. This browser remembers that it was
 * shown. */
function Summary({ entry, tab, children }: { entry: Entry; tab: string | undefined; children: ReactNode }) {
  const key = openedKey(entry.id, entry.run_id)
  const [on, setOn] = useState(() => { try { return localStorage.getItem(key) ? null : tab ?? '' } catch { return null } })
  useEffect(() => { try { localStorage.setItem(key, '1') } catch { /* the summary shows again */ } }, [key])
  if (on !== null && on !== (tab ?? '')) setOn(null)
  const shown = on !== null
  // The download belongs to the calculation (D50 b), so the header offers none over the summary.
  useLayoutEffect(() => {
    if (!shown) return
    useShellUi.setState({ summary: true })
    return () => useShellUi.setState({ summary: false })
  }, [shown])
  return shown ? <ManagedReading entry={entry} onOpen={() => setOn(null)} /> : children
}

function Tab({ id, tab }: { id: ProjectId; tab: string | undefined }) {
  const searchOpen = useShellUi((s) => s.searchOpen)
  const setSearch = useShellUi((s) => s.setSearch)
  const exportOpen = useShellUi((s) => s.exportOpen)
  const setExport = useShellUi((s) => s.setExport)
  const delivered = useReadings((s) => !!doneRun(s, id))
  if (!tab || !(tab in TABS) || !tabOpen(tab as TabKey, delivered)) return <Navigate to={`/p/${id}/oversikt`} replace />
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
