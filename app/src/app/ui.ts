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

interface ShellUi { searchOpen: boolean; query: string; exportOpen: boolean; panelPeek: boolean; setSearch(open: boolean): void; setQuery(query: string): void; setExport(open: boolean): void; setPanelPeek(on: boolean): void }
export const useShellUi = create<ShellUi>()((set) => ({
  searchOpen: false, exportOpen: false,
  /** The search stays as typed when its dialog closes. */
  query: '',
  setQuery: (query) => set({ query }),
  /** The panel opened from the header with nothing picked yet (Moment, Mängdunderlag). */
  panelPeek: false,
  setPanelPeek: (panelPeek) => set({ panelPeek }),
  setSearch: (searchOpen) => set({ searchOpen, exportOpen: false }),
  setExport: (exportOpen) => set({ exportOpen, searchOpen: false }),
}))
