'use client'

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '@/lib/api'

export function useReports() {
  return useQuery({
    queryKey: ['reports'],
    queryFn: api.reports.list,
    refetchInterval: (q) => {
      const list = q.state.data
      return list?.some((r) => r.status === 'generating') ? 3000 : false
    },
  })
}

export function useReport(id: string | null | undefined) {
  return useQuery({
    queryKey: ['report', id],
    queryFn: () => api.reports.get(id as string),
    enabled: Boolean(id),
    refetchInterval: (q) => (q.state.data?.status === 'generating' ? 3000 : false),
  })
}

export function useCreateReport() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: api.reports.create,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['reports'] }),
  })
}

export function useDeleteReport() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: api.reports.delete,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['reports'] }),
  })
}
