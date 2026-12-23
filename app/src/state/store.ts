/** The projects in the list, and the layout this browser remembers. */
import { create } from 'zustand'
import { persist } from 'zustand/middleware'
import type { ProjectId } from '../types/bundle'

interface Store {
  added: ProjectId[]                 // projects in the list, newest first
  ui: { sidebarCollapsed: boolean; panel: 'closed' | 'open' | 'wide'; split: number } // split 0: SPLIT_DEFAULT
  removeProject(id: ProjectId): void
  setUi(p: Partial<Store['ui']>): void
}

export const useStore = create<Store>()(persist((set) => ({
  added: [],
  ui: { sidebarCollapsed: false, panel: 'open', split: 0 },
  removeProject: (id) => set((s) => ({ added: s.added.filter((x) => x !== id) })),
  setUi: (p) => set((s) => ({ ui: { ...s.ui, ...p } })),
}), {
  name: 'estim:live',
  version: 2,
  partialize: ({ ui }) => ({ ui }),
  merge: (saved, current) => ({ ...current, ui: (saved as Partial<Store> | undefined)?.ui ?? current.ui }),
  // version 1 stored the old default split, 0.55, as if it were chosen: start from the default again
  migrate: (s, v) => (v < 2 ? { ui: { ...(s as Store).ui, split: 0 } } : s) as Store,
}))

/** Forget what this browser holds of projects, as when no one is logged in. */
export const forgetProjects = () => useStore.setState({ added: [] })

/** Opens the Källpanel after its X. A wide panel stays wide. */
export function showPanel() { const { ui, setUi } = useStore.getState(); if (ui.panel === 'closed') setUi({ panel: 'open' }) }
