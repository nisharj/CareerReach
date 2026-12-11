import { create } from 'zustand'
import { persist } from 'zustand/middleware'

export const usePreferences = create(persist(
  (set) => ({
    theme: 'system',
    collapsed: false,
    setTheme: (theme) => set({ theme }),
    toggleSidebar: () => set((state) => ({ collapsed: !state.collapsed })),
  }),
  { name: 'careerreach-preferences' },
))
