// Owner: U1. Shell-local UI state that is not persisted (search and export dialogs), and the phone width.
import { useSyncExternalStore } from 'react'
import { create } from 'zustand'

const NARROW = '(max-width: 720px)'
/** A phone's width: the sidebar is its icon rail, whatever the estimator chose on a wider screen. */
export function useNarrow(): boolean {
  return useSyncExternalStore((on) => {
    const m = window.matchMedia(NARROW)
    m.addEventListener('change', on)
    return () => m.removeEventListener('change', on)
  }, () => window.matchMedia(NARROW).matches)
}

interface ShellUi { searchOpen: boolean; query: string; exportOpen: boolean; panelPeek: boolean; summary: boolean; listTab: string; setSearch(open: boolean): void; setQuery(query: string): void; setExport(open: boolean): void; setPanelPeek(on: boolean): void; setListTab(key: string): void }
export const useShellUi = create<ShellUi>()((set) => ({
  searchOpen: false, exportOpen: false,
  /** The search stays as typed when its dialog closes. */
  query: '',
  setQuery: (query) => set({ query }),
  /** The list's status filter pill (bid.ts TABS), kept while the estimator opens a project and comes back. */
  listTab: 'all',
  setListTab: (listTab) => set({ listTab }),
  /** The panel opened from the header with nothing picked yet (Moment, Mängdunderlag). */
  panelPeek: false,
  /** The summary of a finished private reading is on screen, which has no export dialog (project/ProjectShell.tsx). */
  summary: false,
  setPanelPeek: (panelPeek) => set({ panelPeek }),
  setSearch: (searchOpen) => set({ searchOpen, exportOpen: false }),
  setExport: (exportOpen) => set({ exportOpen, searchOpen: false }),
}))
