'use client'

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '@/lib/api'

export function useQueryHistory(datasetId: string | null | undefined) {
  return useQuery({
    queryKey: ['queries', datasetId],
    queryFn: () => api.queries.history(datasetId as string),
    enabled: Boolean(datasetId),
  })
}

export function useRunAIQuery() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: api.queries.ai,
    onSuccess: (_, vars) => {
      qc.invalidateQueries({ queryKey: ['queries', vars.dataset_id] })
    },
  })
}

export function useRunSQLQuery() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: api.queries.sql,
    onSuccess: (_, vars) => {
      qc.invalidateQueries({ queryKey: ['queries', vars.dataset_id] })
    },
  })
}

export function usePinQuery() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: api.queries.pin,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['queries'] }),
  })
}
