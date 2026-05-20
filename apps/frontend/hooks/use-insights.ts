'use client'

import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { api } from '@/lib/api'

export function useInsights(params?: { datasetId?: string; severity?: string; includeDismissed?: boolean }) {
  return useQuery({
    queryKey: ['insights', params],
    queryFn: () => api.insights.list(params),
  })
}

export function useUnreadInsightsCount() {
  return useQuery({
    queryKey: ['insights', 'unread-count'],
    queryFn: api.insights.unreadCount,
    refetchInterval: 30_000,
  })
}

export function useDismissInsight() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: api.insights.dismiss,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['insights'] })
    },
  })
}

export function useSnoozeInsight() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, days }: { id: string; days: number }) => api.insights.snooze(id, days),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['insights'] }),
  })
}

export function useRunInsightsScan() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: api.insights.run,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['insights'] }),
  })
}
