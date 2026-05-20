'use client'

import { create } from 'zustand'

/**
 * Cross-cutting UI state — drawers, modals, mobile nav. Anything that more
 * than one component needs to read/write goes here so we don't lift state
 * up through many layers.
 */
interface UIState {
  insightsDrawerOpen: boolean
  setInsightsDrawerOpen: (open: boolean) => void
  toggleInsightsDrawer: () => void

  mobileNavOpen: boolean
  setMobileNavOpen: (open: boolean) => void
}

export const useUIStore = create<UIState>((set) => ({
  insightsDrawerOpen: false,
  setInsightsDrawerOpen: (insightsDrawerOpen) => set({ insightsDrawerOpen }),
  toggleInsightsDrawer: () => set((s) => ({ insightsDrawerOpen: !s.insightsDrawerOpen })),

  mobileNavOpen: false,
  setMobileNavOpen: (mobileNavOpen) => set({ mobileNavOpen }),
}))
