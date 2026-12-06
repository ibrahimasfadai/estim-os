// Owner: U1. Shell-local UI state that is not persisted (search dialog).
import { create } from 'zustand'

interface ShellUi { searchOpen: boolean; setSearch(open: boolean): void }
export const useShellUi = create<ShellUi>()((set) => ({ searchOpen: false, setSearch: (searchOpen) => set({ searchOpen }) }))
