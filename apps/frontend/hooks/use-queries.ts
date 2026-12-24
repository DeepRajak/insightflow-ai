'use client'

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, ApiError } from '@/lib/api'

import { workspaceKey } from './poll'

// Everything here starts with 'queries', so one call brings all of it up to date after a question.
const refreshed = { queryKey: ['queries'] }

/** Questions and SQL run on a dataset by anyone in the workspace, newest first. */
export function useQueryHistory(datasetId: string | null | undefined) {
  return useQuery({
    queryKey: ['queries', workspaceKey(), datasetId],
    queryFn: () => api.queries.history(datasetId as string),
    enabled: Boolean(datasetId),
    // It only grows when something is run here, and that refreshes it.
    staleTime: 5 * 60_000,
  })
}

/** AI calls the workspace has used today. */
export function useAIUsage() {
  return useQuery({ queryKey: ['queries', 'usage'], queryFn: api.queries.usage, staleTime: 5 * 60_000 })
}

/** This person's own questions with their answers, oldest first. Read once: the page adds what is asked after that. */
export function useAsked(datasetId: string) {
  return useQuery({
    queryKey: ['asked', workspaceKey(), datasetId],
    queryFn: () => api.queries.mine(datasetId),
    staleTime: Infinity,
    gcTime: Infinity,
  })
}

export function useRunSQLQuery() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: api.queries.sql,
    onSuccess: () => {
      qc.invalidateQueries(refreshed)
    },
  })
}

/**
 * Puts an answer on a dashboard, made on the spot when only a name is given. When the dashboard was made
 * and the chart then failed, the dashboard is in the list, so a second try does not make another one.
 */
export function useAddToDashboard(queryId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async ({ id, name }: { id?: string; name: string }) => {
      if (id) return api.dashboards.addChart(id, queryId)
      const made = await api.dashboards.create({ name })
      return api.dashboards.addChart(made.id, queryId).catch((e: unknown) => {
        const why = e instanceof ApiError ? ` ${e.message}` : ' Choose it in the list to try again.'
        throw new Error(`${made.name} was made, but the chart was not added.${why}`)
      })
    },
    onSuccess: ({ id }) => void qc.invalidateQueries({ queryKey: ['dashboard', id] }),
    onSettled: () => void qc.invalidateQueries({ queryKey: ['dashboards'] }),
  })
}

/** A switch, so it counts as done only once the page shows the new position. */
export function useVerifyQuery() {
  const qc = useQueryClient()
  return useMutation({ mutationFn: api.queries.verify, onSuccess: () => qc.invalidateQueries(refreshed) })
}
