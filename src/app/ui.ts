// Owner: U1. Shell-local UI state that is not persisted (search and export dialogs).
import { create } from 'zustand'

interface ShellUi { searchOpen: boolean; exportOpen: boolean; setSearch(open: boolean): void; setExport(open: boolean): void }
export const useShellUi = create<ShellUi>()((set) => ({
  searchOpen: false, exportOpen: false,
  setSearch: (searchOpen) => set({ searchOpen, exportOpen: false }),
  setExport: (exportOpen) => set({ exportOpen, searchOpen: false }),
}))
