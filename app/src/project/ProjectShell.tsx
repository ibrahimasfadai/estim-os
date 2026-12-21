// Owner: U1. Layout: tab content (main) + Källpanel with splitter. Tabs are fixed file paths.
import { useEffect, useState, type ReactNode } from 'react'
import { useParams, Navigate } from 'react-router'
import { isProjectId } from '../projects'
import type { ProjectId } from '../types/bundle'
import { ProjectProvider } from './context'
import { SearchModal } from './Search'
import { ExportDialog } from './ExportDialog'
import { useShellUi } from '../app/ui'
import { useReadingOf, useReadings } from '../app/readings'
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
import Kallpanel from './Kallpanel/Kallpanel'
import { SHOW, tabShown } from '../lib/truth'
import { DELIVERED_TABS } from '../app/nav'

export const TABS = { oversikt: Oversikt, underlag: Underlag, krav: Krav, moment: Moment, inkop: Inkop, mangder: Mangder, anbud: Anbud, installningar: Installningar, komplettera: Komplettera } as const
export type TabKey = keyof typeof TABS

export default function ProjectShell() {
  const { id, tab } = useParams()
  const loaded = useReadings((s) => s.loaded)
  const reading = useReadingOf(id)
  const job = useReadings(s => s.list.find(r => r.id === id && r.reading.job))
  const delivered = useReadings(s => id ? s.delivered[id] : undefined)
  const setPeek = useShellUi((s) => s.setPanelPeek)
  // an empty panel opened from the header belongs to Moment and Mängdunderlag only
  useEffect(() => { if (tab !== 'moment' && tab !== 'mangder') setPeek(false) }, [tab, setPeek])
  if (!isProjectId(id)) return <Navigate to="/projekt" replace />
  if (!loaded) return <Skeleton />
  const done = delivered?.run_id ?? (job?.reading.job === 'completed' ? job.run_id : undefined)
  if (job && !done) return <ManagedReading key={job.run_id} entry={job} />
  if (done) {
    return <Summary key={`${id}:${done}`} entry={job ?? { id, run_id: done, reading: { job: 'completed', running: false, reason: null, end: null } }} tab={tab}>
      {delivered && <Tab id={id} tab={tab} />}
    </Summary>
  }
  if (reading) return <Reading key={id} slug={id} />
  return <Tab id={id} tab={tab} />
}

/** A private reading shows what it read once, as it ends or on the first open after (D52); every later open lands on
 * Översikt. This browser remembers that it was shown. */
function Summary({ entry, tab, children }: { entry: Entry; tab: string | undefined; children: ReactNode }) {
  const key = `estim.summary.${entry.id}.${entry.run_id}`
  const [first] = useState(() => { try { return localStorage.getItem(key) ? null : tab ?? '' } catch { return null } })
  const [closed, close] = useState(false)
  useEffect(() => { try { localStorage.setItem(key, '1') } catch { /* the summary shows again */ } }, [key])
  if (first !== null && !closed && (tab ?? '') === first) return <ManagedReading entry={entry} onOpen={() => close(true)} />
  return <>{children ?? <Skeleton />}</>
}

function Tab({ id, tab }: { id: ProjectId; tab: string | undefined }) {
  const searchOpen = useShellUi((s) => s.searchOpen)
  const setSearch = useShellUi((s) => s.setSearch)
  const exportOpen = useShellUi((s) => s.exportOpen)
  const setExport = useShellUi((s) => s.setExport)
  const delivered = useReadings((s) => !!s.delivered[id])
  if (!tab || !(tab in TABS) || !tabShown(tab) || (delivered && !DELIVERED_TABS.includes(tab as TabKey))) return <Navigate to={`/p/${id}/oversikt`} replace />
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
