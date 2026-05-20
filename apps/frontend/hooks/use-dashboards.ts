'use client'

import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { api } from '@/lib/api'

export function useDashboards() {
  return useQuery({
    queryKey: ['dashboards'],
    queryFn: api.dashboards.list,
    staleTime: 30_000,
  })
}

export function useDashboard(id: string | null | undefined) {
  return useQuery({
    queryKey: ['dashboard', id],
    queryFn: () => api.dashboards.get(id as string),
    enabled: Boolean(id),
  })
}

export function useCreateDashboard() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: api.dashboards.create,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['dashboards'] }),
  })
}

export function useUpdateDashboard(id: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: { name?: string; layout_json?: unknown[] }) =>
      api.dashboards.update(id, body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['dashboard', id] })
      qc.invalidateQueries({ queryKey: ['dashboards'] })
    },
  })
}

export function useDeleteDashboard() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: api.dashboards.delete,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['dashboards'] }),
  })
}

export function useToggleShare(id: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => api.dashboards.toggleShare(id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['dashboard', id] }),
  })
}
