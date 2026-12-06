// Owner: U1. Layout: tab content (main) + Källpanel with splitter. Tabs are fixed file paths.
import { useParams, Navigate } from 'react-router'
import { isProjectId } from '../projects'
import { ProjectProvider } from './context'
import Oversikt from './tabs/Oversikt'
import Moment from './tabs/Moment'
import Risker from './tabs/Risker'
import Installningar from './tabs/Installningar'
import Underlag from './tabs/Underlag'
import Krav from './tabs/Krav'
import Mangder from './tabs/Mangder'
import Fragor from './tabs/Fragor'
import Anbud from './tabs/Anbud'
import Kallpanel from './Kallpanel/Kallpanel'

export const TABS = { oversikt: Oversikt, moment: Moment, underlag: Underlag, krav: Krav, mangder: Mangder, fragor: Fragor, risker: Risker, anbud: Anbud, installningar: Installningar } as const
export type TabKey = keyof typeof TABS

export default function ProjectShell() {
  const { id, tab } = useParams()
  if (!isProjectId(id)) return <Navigate to="/projekt" replace />
  const T = TABS[(tab as TabKey) ?? 'oversikt'] ?? Oversikt
  return (
    <ProjectProvider id={id}>
      <div style={{ display: 'flex', alignItems: 'flex-start' }}>
        <div style={{ flex: '999 1 760px', minWidth: 0 }}><T /></div>
        <Kallpanel />
      </div>
    </ProjectProvider>
  )
}
