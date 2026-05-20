'use client'

import { useQuery, type UseQueryResult } from '@tanstack/react-query'
import { api, type DatasetDetail, type DatasetListItem } from '@/lib/api'

/**
 * List all datasets in the user's workspace.
 * Auto-polls every 3s while ANY dataset is in pending/running EDA.
 */
export function useDatasets(): UseQueryResult<DatasetListItem[]> {
  return useQuery({
    queryKey: ['datasets'],
    queryFn: api.datasets.list,
    refetchInterval: (q) => {
      const list = q.state.data as DatasetListItem[] | undefined
      return list?.some((d) => d.eda_status === 'pending' || d.eda_status === 'running')
        ? 3000
        : false
    },
  })
}

/**
 * Fetch a single dataset's full detail.
 * Auto-polls every 3s while EDA is in progress.
 */
export function useDataset(id: string | null | undefined): UseQueryResult<DatasetDetail> {
  return useQuery({
    queryKey: ['dataset', id],
    queryFn: () => api.datasets.get(id as string),
    enabled: Boolean(id),
    refetchInterval: (q) => {
      const status = q.state.data?.eda_status
      return status === 'pending' || status === 'running' ? 3000 : false
    },
  })
}

/** Stable preview rows for a dataset (no polling). */
export function useDatasetPreview(id: string | null | undefined, limit = 100) {
  return useQuery({
    queryKey: ['dataset', id, 'preview', limit],
    queryFn: () => api.datasets.preview(id as string, limit),
    enabled: Boolean(id),
    staleTime: 60_000,
  })
}
