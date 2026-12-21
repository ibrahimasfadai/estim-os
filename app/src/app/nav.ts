// Owner: U1. Project tab navigation (sidebar sub-menu and the collapsed-sidebar tab bar).
import { Calculator, ShoppingCart, FilePenLine, LayoutGrid, Ruler, ScanLine, Settings, Upload, type LucideIcon } from 'lucide-react'
import { matchPath } from 'react-router'
import type { ProjectBundle } from '../types/bundle'
import type { TabKey } from '../project/ProjectShell'
import { tabShown } from '../lib/truth'

export interface TabDef { key: TabKey; label: string; Icon: LucideIcon }

export function projectTabs(b: ProjectBundle | null): TabDef[] {
  const all: TabDef[] = [
    { key: 'oversikt', label: 'Översikt', Icon: LayoutGrid },
    { key: 'underlag', label: 'Underlag', Icon: Upload },
    { key: 'krav', label: 'Leveranskrav', Icon: ScanLine },
    { key: 'moment', label: 'Moment', Icon: Calculator },
    { key: 'inkop', label: 'Inköpslista', Icon: ShoppingCart },
    { key: 'mangder', label: 'Mängdunderlag', Icon: Ruler },
    { key: 'anbud', label: b?.anbud.title || 'Anbud', Icon: FilePenLine },
    { key: 'installningar', label: 'Inställningar', Icon: Settings },
  ]
  return all.filter((t) => tabShown(t.key))
}

/** Where a project of the list, the sidebar or Start's continue link opens. */
export const projectPath = (p: { id: string }) => `/p/${p.id}/oversikt`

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
