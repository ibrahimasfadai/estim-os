// Owner: U1. Project tab navigation (sidebar sub-menu and the collapsed-sidebar tab bar).
import { Calculator, FilePenLine, FileText, LayoutGrid, MessageCircleQuestion, Ruler, ScanLine, Settings, TriangleAlert, type LucideIcon } from 'lucide-react'
import { matchPath } from 'react-router'
import type { ProjectBundle } from '../types/bundle'
import type { TabKey } from '../project/ProjectShell'

/** Summary tabs: the Källpanel stays out of the way until something with a source is picked. */
export const WIDE_TABS: ReadonlySet<string> = new Set(['oversikt', 'anbud', 'risker', 'installningar'])

export interface TabDef { key: TabKey; label: string; Icon: LucideIcon }

export function projectTabs(b: ProjectBundle | null): TabDef[] {
  return [
    { key: 'oversikt', label: 'Översikt', Icon: LayoutGrid },
    { key: 'moment', label: 'Vad ska göras', Icon: Calculator },
    { key: 'underlag', label: 'Underlag', Icon: FileText },
    { key: 'krav', label: 'Kravkontroll', Icon: ScanLine },
    { key: 'mangder', label: 'Mängdunderlag', Icon: Ruler },
    { key: 'fragor', label: 'Frågor', Icon: MessageCircleQuestion },
    { key: 'risker', label: 'Risker', Icon: TriangleAlert },
    { key: 'anbud', label: b?.anbud.title || 'Anbud', Icon: FilePenLine },
    { key: 'installningar', label: 'Inställningar', Icon: Settings },
  ]
}

export type Where =
  | { kind: 'home' }
  | { kind: 'list' }
  | { kind: 'upload' }
  | { kind: 'reading' }
  | { kind: 'project'; id: string; tab: string }

export function where(pathname: string): Where {
  const m = matchPath('/p/:id/:tab', pathname)
  if (m?.params.id) return { kind: 'project', id: m.params.id, tab: m.params.tab ?? 'oversikt' }
  const m1 = matchPath('/p/:id', pathname)
  if (m1?.params.id) return { kind: 'project', id: m1.params.id, tab: 'oversikt' }
  if (pathname.startsWith('/projekt')) return { kind: 'list' }
  if (pathname.startsWith('/nytt/las')) return { kind: 'reading' }
  if (pathname.startsWith('/nytt')) return { kind: 'upload' }
  return { kind: 'home' }
}
