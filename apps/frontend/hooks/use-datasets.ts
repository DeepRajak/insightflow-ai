'use client'

import { useMutation, useQuery, useQueryClient, type QueryClient, type UseQueryResult } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import { toast } from 'sonner'
import { api, ApiError, type Cadence, type DatasetDetail, type DatasetListItem, type DatasetUses } from '@/lib/api'

export const isReading = (d: Pick<DatasetListItem, 'eda_status'>) =>
  d.eda_status === 'pending' || d.eda_status === 'running'

const LONG = 2 * 60_000
const GIVE_UP = 10 * 60_000

/** When this tab first saw each load running. */
const since = new Map<string, number>()

/** Ask often at first, then less, then not at all. A load that takes ten minutes is not going to finish. */
function pace(datasets: DatasetListItem[] | undefined): number | false {
  let waited = Infinity
  for (const d of datasets ?? []) {
    if (!isReading(d)) {
      since.delete(d.id)
      continue
    }
    const began = since.get(d.id) ?? Date.now()
    since.set(d.id, began)
    waited = Math.min(waited, Date.now() - began)
  }
  if (waited >= GIVE_UP) return false
  return waited < 20_000 ? 3_000 : waited < LONG ? 6_000 : 20_000
}

/** True once a load has run for two minutes, as of `now`. */
export const isSlow = (d: DatasetListItem, now: number) => isReading(d) && now - (since.get(d.id) ?? now) >= LONG

export const problemText = (e: unknown, fallback: string) =>
  e instanceof ApiError
    ? e.message
    : e instanceof TypeError
      ? 'The server did not answer. It may be waking up, so try again in a minute.'
      : fallback

/** Every dataset in the workspace. */
export function useDatasets(): UseQueryResult<DatasetListItem[]> {
  return useQuery({
    queryKey: ['datasets'],
    queryFn: api.datasets.list,
    refetchInterval: (q) => pace(q.state.data),
  })
}

export function useDataset(id: string | null | undefined): UseQueryResult<DatasetDetail> {
  const qc = useQueryClient()
  const query = useQuery({
    queryKey: ['dataset', id],
    queryFn: () => api.datasets.get(id as string),
    enabled: Boolean(id),
    refetchInterval: (q) => pace(q.state.data && [q.state.data]),
  })
  // The parts read on their own are fetched again once, when a load ends.
  const reading = query.data ? isReading(query.data) : false
  const was = useRef(reading)
  useEffect(() => {
    if (was.current && !reading) {
      for (const part of ['changes', 'preview', 'ai-context']) qc.invalidateQueries({ queryKey: ['dataset', id, part] })
      for (const key of ['datasets', 'brief', 'insights']) qc.invalidateQueries({ queryKey: [key] })
    }
    was.current = reading
  }, [reading, id, qc])
  return query
}

/** Only this dataset, not the parts under the same key. */
const refresh = (qc: QueryClient, id: string) => qc.invalidateQueries({ queryKey: ['dataset', id], exact: true })

/** A definition or a rule changed, so what the AI is told did too. */
export function refreshDefinitions(qc: QueryClient, id: string) {
  qc.invalidateQueries({ queryKey: ['dataset', id, 'ai-context'] })
  return refresh(qc, id)
}

/** The server just began reading this dataset. Say so at once, and start the clock again. */
export function loadStarted(qc: QueryClient, id: string) {
  since.delete(id)
  qc.setQueryData<DatasetDetail>(['dataset', id], (d) => d && { ...d, eda_status: 'pending' })
  for (const key of ['datasets', 'brief']) qc.invalidateQueries({ queryKey: [key] })
  return refresh(qc, id)
}

/** What each load brought, newest first. */
export function useDatasetChanges(id: string) {
  return useQuery({ queryKey: ['dataset', id, 'changes'], queryFn: () => api.datasets.changes(id) })
}

/** Only ask when no load is running. The server would refuse, and a second try costs it a full read. */
export function useDatasetPreview(id: string, enabled: boolean) {
  return useQuery({
    queryKey: ['dataset', id, 'preview'],
    queryFn: () => api.datasets.preview(id),
    enabled,
    retry: false,
    staleTime: 5 * 60_000,
  })
}

export function useAiContext(id: string) {
  return useQuery({
    queryKey: ['dataset', id, 'ai-context'],
    queryFn: () => api.datasets.aiContext(id),
    staleTime: 5 * 60_000,
  })
}

/** The columns someone still has to look at: found by their name or their values, not chosen by a person. */
export function useFoundPrivate(id: string): string[] {
  return (useAiContext(id).data?.columns ?? []).filter((c) => c.hidden && c.source !== 'person').map((c) => c.name)
}

/** What is built on it. Null while that is not known, and then nothing is said about it. */
export function useDatasetUses(id: string): DatasetUses | null {
  const { data } = useQuery({ queryKey: ['dataset', id, 'uses'], queryFn: () => api.datasets.uses(id), retry: false })
  if (!data) return null
  const { investigations = [], goals = [], dashboards = [] } = data
  return investigations.length + goals.length + dashboards.length ? { investigations, goals, dashboards } : null
}

/** Read the file or the source again. Also gets a load that stopped going. */
export function useReload(id: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => api.datasets.reprocess(id),
    onSuccess: () => loadStarted(qc, id),
    onError: (e) => toast.error(problemText(e, 'Could not start again')),
  })
}

export function useRename(id: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (name: string) => api.datasets.rename(id, name),
    onSuccess: (_, name) => {
      qc.setQueryData<DatasetDetail>(['dataset', id], (d) => d && { ...d, name })
      for (const key of ['datasets', 'brief']) qc.invalidateQueries({ queryKey: [key] })
    },
  })
}

export function useSetCadence(id: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (cadence: Cadence) => api.datasets.setCadence(id, cadence),
    onSuccess: ({ cadence }) => {
      qc.setQueryData<DatasetDetail>(['dataset', id], (d) => d && { ...d, refresh_cadence: cadence })
      toast.success('Saved')
    },
    onError: (e) => toast.error(problemText(e, 'Could not save')),
  })
}

export function useDeleteDataset() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: api.datasets.delete,
    onSuccess: (_, id) => {
      qc.removeQueries({ queryKey: ['dataset', id] })
      // Everything built on it is gone too.
      for (const key of ['datasets', 'brief', 'insights', 'investigations', 'documents', 'goals', 'dashboards', 'dashboard']) {
        qc.invalidateQueries({ queryKey: [key] })
      }
      toast.success('Dataset deleted')
    },
    onError: (e) => toast.error(problemText(e, 'Could not delete the dataset')),
  })
}

export function useAddSample() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: api.datasets.addSample,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['datasets'] })
      qc.invalidateQueries({ queryKey: ['brief'] })
      toast.success('Sample shop added. It takes a few seconds to read.')
    },
    onError: (e) => toast.error(problemText(e, 'Could not add the sample')),
  })
}

export function useSaveNotes(datasetId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (notes: string) => api.datasets.saveNotes(datasetId, notes),
    onSuccess: () => {
      refreshDefinitions(qc, datasetId)
      toast.success('Saved. New answers will follow these rules.')
    },
    onError: (e) => toast.error(problemText(e, 'Could not save')),
  })
}
