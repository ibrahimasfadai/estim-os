// Owner: U1. Project tab navigation (sidebar sub-menu and the collapsed-sidebar tab bar).
import { Calculator, ShoppingCart, FilePenLine, LayoutGrid, MessageCircleQuestionMark, Ruler, ScanLine, Settings, Upload, type LucideIcon } from 'lucide-react'
import { matchPath } from 'react-router'
import type { ProjectBundle } from '../types/bundle'
import type { TabKey } from '../project/ProjectShell'
import { tabShown } from '../lib/truth'

export interface TabDef { key: TabKey; label: string; Icon: LucideIcon }

/** The tabs a private reading that is done opens with. Frågor och risker is its own: a run this browser keeps lists its
 * questions on Anbud. */
export const DELIVERED_TABS: readonly TabKey[] = ['oversikt', 'underlag', 'krav', 'moment', 'inkop', 'mangder', 'anbud', 'fragor', 'installningar']
/** Whether a project opens a tab: a private reading that is done, or a run this browser keeps. */
export const tabOpen = (key: TabKey, delivered: boolean) => (delivered ? DELIVERED_TABS.includes(key) : key !== 'fragor' && tabShown(key))
/** The tabs that offer the Källpanel from the header. */
export const PANEL_TABS: readonly string[] = ['moment', 'mangder', 'fragor']

export function projectTabs(b: ProjectBundle | null, delivered = false): TabDef[] {
  const all: TabDef[] = [
    { key: 'oversikt', label: 'Översikt', Icon: LayoutGrid },
    { key: 'underlag', label: 'Underlag', Icon: Upload },
    { key: 'krav', label: 'Leveranskrav', Icon: ScanLine },
    { key: 'moment', label: 'Moment', Icon: Calculator },
    { key: 'inkop', label: 'Inköpslista', Icon: ShoppingCart },
    { key: 'mangder', label: 'Mängdunderlag', Icon: Ruler },
    { key: 'anbud', label: (!delivered && b?.anbud.title) || 'Anbud', Icon: FilePenLine },
    { key: 'fragor', label: 'Frågor och risker', Icon: MessageCircleQuestionMark },
    { key: 'installningar', label: 'Inställningar', Icon: Settings },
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
  | { kind: 'group' }
  | { kind: 'upload' }
  | { kind: 'project'; id: string; tab: string }

export function where(pathname: string): Where {
  const m = matchPath('/p/:id/:tab', pathname)
  if (m?.params.id) return { kind: 'project', id: m.params.id, tab: m.params.tab ?? 'oversikt' }
  const m1 = matchPath('/p/:id', pathname)
  if (m1?.params.id) return { kind: 'project', id: m1.params.id, tab: 'oversikt' }
  if (pathname.startsWith('/koncern')) return { kind: 'group' }
  if (pathname.startsWith('/projekt')) return { kind: 'list' }
  if (pathname.startsWith('/nytt')) return { kind: 'upload' }
  return { kind: 'home' }
}
