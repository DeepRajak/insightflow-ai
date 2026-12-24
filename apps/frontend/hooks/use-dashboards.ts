'use client'

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'

import { createSaver, type SaveState } from '@/components/dashboard/saver'
import { contentOf, hasContent, readWidgets, type Widget } from '@/components/dashboard/types'
import { api, ApiError, type DashboardDetail, type DashboardListItem } from '@/lib/api'

export function useDashboards() {
  return useQuery({
    queryKey: ['dashboards'],
    queryFn: api.dashboards.list,
    staleTime: 30_000,
  })
}

export function useDashboard(id: string) {
  return useQuery({
    queryKey: ['dashboard', id],
    queryFn: () => api.dashboards.get(id),
    // A save sends the whole page. Without this, a tab left open would put its old version over a newer one.
    refetchOnWindowFocus: 'always',
  })
}

export interface Draft {
  name: string
  widgets: Widget[]
}

/** Names one state of the name and the layout. A server that does not send it yet keeps the last save. */
const versionOf = (board: DashboardListItem) => (board as { version?: string }).version ?? null

const read = (board: DashboardListItem): Draft => ({ name: board.name, widgets: readWidgets(board.layout_json) })

/**
 * The board while it is being changed. Every change is shown at once and saved by itself shortly
 * after. What the server sends never replaces a change that has not been saved yet.
 */
export function useBoardDraft(board: DashboardDetail) {
  const qc = useQueryClient()
  const id = board.id
  const [draft, setDraft] = useState(() => read(board))
  const [status, setStatus] = useState<{ state: SaveState; error?: string }>({ state: 'saved' })
  const current = useRef(draft)
  /** The version the changes here were made to. */
  const base = useRef(versionOf(board))
  /** Someone else saved first. The draft stays as it is until the person chooses. */
  const [newer, setNewer] = useState<DashboardDetail | null>(null)

  const [saver] = useState(() =>
    createSaver<Draft>(
      async ({ name, widgets }) => {
        const saved = await api.dashboards.update(id, { name, layout_json: widgets, version: base.current }).catch(async (e) => {
          // A private column on a shared dashboard is a 409 too. The version tells the two apart.
          if (e instanceof ApiError && e.status === 409) {
            const now = await api.dashboards.get(id).catch(() => null)
            if (now && versionOf(now) !== base.current) setNewer(now)
          }
          throw e
        })
        base.current = versionOf(saved)
        setNewer(null)
        const key = ['dashboard', id]
        // An answer that left before this save would bring the old layout back.
        await qc.cancelQueries({ queryKey: key })
        qc.setQueryData<DashboardDetail>(key, (old) => old && { ...old, ...saved })
        const known = qc.getQueryData<DashboardDetail>(key)
        if (!known || widgets.some((w) => !hasContent(w, contentOf(known)))) void qc.invalidateQueries({ queryKey: key })
        void qc.invalidateQueries({ queryKey: ['dashboards'] })
      },
      (state, e) =>
        setStatus({
          state,
          error: state !== 'failed' ? undefined : e instanceof ApiError && e.status < 500 ? e.message : 'The server did not answer.',
        }),
    ),
  )

  const change = useCallback(
    (next: Partial<Draft>, now = false) => {
      current.current = { ...current.current, ...next }
      setDraft(current.current)
      saver.change(current.current, now)
    },
    [saver],
  )

  useEffect(() => {
    if (!saver.idle()) return
    base.current = versionOf(board)
    current.current = read(board)
    setDraft(current.current)
  }, [board, saver])

  useEffect(() => {
    if (status.state === 'saved') return
    const warn = (e: BeforeUnloadEvent) => e.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [status.state])

  // Leaving for another page of the site: send what is waiting, and say so if that fails.
  useEffect(
    () => () => {
      void saver.flush().then((saved) => {
        if (!saved) toast.error(`The last changes to "${current.current.name}" were not saved.`)
      })
    },
    [saver],
  )

  function takeTheirs() {
    if (!newer) return
    saver.forget()
    base.current = versionOf(newer)
    current.current = read(newer)
    setDraft(current.current)
    qc.setQueryData(['dashboard', id], newer)
    setNewer(null)
  }

  function keepMine() {
    if (!newer) return
    base.current = versionOf(newer)
    setNewer(null)
    void saver.flush()
  }

  return {
    ...draft,
    /** Set when someone else saved first. Nothing more is saved until the person chooses one of the two. */
    clash: newer && { takeTheirs, keepMine },
    /** The newest version, for code that runs later than the render it was written in. */
    latest: () => current.current,
    change,
    status,
    /** Send what is waiting now. Resolves to true when everything is saved. */
    flush: saver.flush,
    /** Stop saving, because the board was deleted. */
    drop: saver.drop,
  }
}

export type BoardDraft = ReturnType<typeof useBoardDraft>

/** Make a dashboard and put its first widgets on it. `filled` is false when only the second part failed. */
export function useCreateDashboard() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async ({ name, widgets }: { name: string; widgets: Widget[] }) => {
      const board = await api.dashboards.create({ name })
      if (!widgets.length) return { board, filled: true }
      const filled = await api.dashboards.update(board.id, { layout_json: widgets }).then(() => true, () => false)
      return { board, filled }
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ['dashboards'] }),
  })
}

export function useDeleteDashboard() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: api.dashboards.delete,
    onSuccess: (_, id) => {
      // Asked for again if the browser's Back leads to it, and not while its page is still open.
      void qc.invalidateQueries({ queryKey: ['dashboard', id], refetchType: 'none' })
      return qc.invalidateQueries({ queryKey: ['dashboards'] })
    },
  })
}

/** Open or close the public link. A null body closes it. */
export function useShareDashboard(id: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: Parameters<typeof api.dashboards.share>[1] | null) =>
      body ? api.dashboards.share(id, body) : api.dashboards.unshare(id),
    onSuccess: (saved) => {
      qc.setQueryData<DashboardDetail>(['dashboard', id], (old) => old && { ...old, ...saved })
      void qc.invalidateQueries({ queryKey: ['dashboards'] })
    },
  })
}
