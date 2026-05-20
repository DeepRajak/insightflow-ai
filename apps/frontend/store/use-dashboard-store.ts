'use client'

import { create } from 'zustand'

/**
 * Widget shape — matches what's serialized into Dashboard.layout_json on the backend.
 */
export interface Widget {
  id: string
  type: 'chart' | 'kpi_card' | 'text' | 'filter'
  query_id?: string
  position: { x: number; y: number; w: number; h: number }
  config?: Record<string, unknown>
}

interface DashboardState {
  /** Active dashboard being edited (null when on list page). */
  activeId: string | null
  setActive: (id: string | null) => void

  /** In-flight widget array — diverges from server until saved. */
  widgets: Widget[]
  setWidgets: (widgets: Widget[]) => void
  addWidget: (w: Widget) => void
  removeWidget: (id: string) => void
  updateWidget: (id: string, patch: Partial<Widget>) => void
  reorderWidgets: (ids: string[]) => void

  /** Has the canvas been modified since last save? */
  dirty: boolean
  setDirty: (dirty: boolean) => void

  reset: () => void
}

export const useDashboardStore = create<DashboardState>((set) => ({
  activeId: null,
  setActive: (activeId) => set({ activeId, widgets: [], dirty: false }),

  widgets: [],
  setWidgets: (widgets) => set({ widgets, dirty: false }),

  addWidget: (w) => set((s) => ({ widgets: [...s.widgets, w], dirty: true })),
  removeWidget: (id) =>
    set((s) => ({ widgets: s.widgets.filter((w) => w.id !== id), dirty: true })),

  updateWidget: (id, patch) =>
    set((s) => ({
      widgets: s.widgets.map((w) => (w.id === id ? { ...w, ...patch } : w)),
      dirty: true,
    })),

  reorderWidgets: (ids) =>
    set((s) => {
      const map = new Map(s.widgets.map((w) => [w.id, w]))
      return { widgets: ids.map((id) => map.get(id)).filter(Boolean) as Widget[], dirty: true }
    }),

  dirty: false,
  setDirty: (dirty) => set({ dirty }),

  reset: () => set({ activeId: null, widgets: [], dirty: false }),
}))
