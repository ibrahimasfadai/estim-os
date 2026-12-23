// Owner: U1. Project tab navigation (sidebar sub-menu and the collapsed-sidebar tab bar).
import { Calculator, ShoppingCart, FilePenLine, LayoutGrid, Ruler, ScanLine, Upload, type LucideIcon } from 'lucide-react'
import { matchPath } from 'react-router'
import type { TabKey } from '../project/ProjectShell'

export interface TabDef { key: TabKey; label: string; Icon: LucideIcon }

/** Whether a project opens a tab. A private reading that is done has no Anbud, since no price can be entered on one. A
 * run this browser keeps lists its questions there and has no Frågor och risker. Frågor och risker and Komplettera are
 * in no navigation, as in the reference design (map §16, §17): links lead there. */
export const tabOpen = (key: TabKey, delivered: boolean) => key !== (delivered ? 'anbud' : 'fragor')
/** The tabs that offer the Källpanel from the header. */
export const PANEL_TABS: readonly string[] = ['moment', 'mangder', 'fragor']

export function projectTabs(delivered = false): TabDef[] {
  const all: TabDef[] = [
    { key: 'oversikt', label: 'Översikt', Icon: LayoutGrid },
    { key: 'underlag', label: 'Underlag', Icon: Upload },
    { key: 'krav', label: 'Leveranskrav', Icon: ScanLine },
    { key: 'moment', label: 'Kalkyl', Icon: Calculator },
    { key: 'inkop', label: 'Inköp', Icon: ShoppingCart },
    { key: 'mangder', label: 'Mängdunderlag', Icon: Ruler },
    { key: 'anbud', label: 'Anbud', Icon: FilePenLine },
  ]
  return all.filter((t) => tabOpen(t.key, delivered))
}

/** A project of the list, the sidebar or Start's continue link; `upload` marks one whose files are not all sent. */
export interface Openable { id: string; upload?: 'open' }
/** Where it opens: an unsent upload continues on Nytt projekt, any other project opens on Översikt. */
export const projectPath = (p: Openable) => (p.upload ? `/nytt/${p.id}` : `/p/${p.id}/oversikt`)

export type Where =
  | { kind: 'home' }
  | { kind: 'list' }
  | { kind: 'upload' }
  | { kind: 'project'; id: string; tab: string }

export function where(pathname: string): Where {
  const m = matchPath('/p/:id/:tab', pathname)
  if (m?.params.id) return { kind: 'project', id: m.params.id, tab: m.params.tab ?? 'oversikt' }
  const m1 = matchPath('/p/:id', pathname)
  if (m1?.params.id) return { kind: 'project', id: m1.params.id, tab: 'oversikt' }
  if (pathname.startsWith('/projekt')) return { kind: 'list' }
  if (pathname.startsWith('/nytt')) return { kind: 'upload' }
  return { kind: 'home' }
}
