'use client'

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useRouter } from 'next/navigation'
import { toast } from 'sonner'

import { api, type InvestigationDetail, type InvestigationStatus, type StartInvestigation } from '@/lib/api'

import { pollWhile, workspaceKey } from './poll'
import { problemText } from './use-datasets'

export const isWorking = (status?: InvestigationStatus) => status === 'queued' || status === 'running'

export function useBrief() {
  return useQuery({
    queryKey: ['brief', workspaceKey()],
    queryFn: api.brief,
    refetchInterval: (q) => {
      const brief = q.state.data
      if (!brief) return false
      const busy = [
        ...brief.processing.map((p) => p.dataset_id),
        ...brief.investigations.filter((i) => isWorking(i.status)).map((i) => i.id),
      ]
      return pollWhile(q, busy.sort().join())
    },
  })
}

export function useInvestigations() {
  return useQuery({
    queryKey: ['investigations', workspaceKey()],
    queryFn: () => api.investigations.list(),
    refetchInterval: (q) =>
      pollWhile(q, (q.state.data ?? []).filter((i) => isWorking(i.status)).map((i) => i.id).join()),
  })
}

/** Follows an investigation while it runs, then stops asking. */
export function useInvestigation(id: string) {
  return useQuery({
    queryKey: ['investigation', id],
    queryFn: () => api.investigations.get(id),
    refetchInterval: (q) => pollWhile(q, isWorking(q.state.data?.status) ? id : '', 1200),
  })
}

export function useInvestigateOptions(datasetId: string, enabled: boolean) {
  return useQuery({
    queryKey: ['investigate-options', datasetId],
    queryFn: () => api.datasets.investigateOptions(datasetId),
    enabled,
  })
}

/** Start one and go to its page, where the steps appear as they happen. */
export function useStartInvestigation() {
  const router = useRouter()
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: StartInvestigation) => api.investigations.start(body),
    onSuccess: (row) => {
      qc.invalidateQueries({ queryKey: ['investigations'] })
      qc.invalidateQueries({ queryKey: ['brief'] })
      router.push(`/investigations/${row.id}`)
    },
    onError: (e) => toast.error(problemText(e, 'Could not start the investigation. Try again.')),
  })
}

/** The same choices as a run that did not finish. */
export function sameAgain(run: InvestigationDetail): StartInvestigation {
  const { metric, time_column, grain, period, compare_to, question } = run.params ?? {}
  return {
    dataset_id: run.dataset_id,
    metric,
    time_column,
    grain,
    period,
    compare_to,
    question,
    insight_id: run.insight_id ?? undefined,
  }
}

/** What it turned out to be, in someone's own words. Null takes it away. The Brief drops a finding that has an ending. */
export function useSetOutcome(id: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (text: string | null) => api.investigations.setOutcome(id, text),
    onSuccess: ({ outcome }) => {
      qc.setQueryData<InvestigationDetail>(['investigation', id], (was) => was && { ...was, outcome })
      qc.invalidateQueries({ queryKey: ['investigations'] })
      qc.invalidateQueries({ queryKey: ['brief'] })
      qc.invalidateQueries({ queryKey: ['insights'] })
    },
  })
}

export function useDeleteInvestigation() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: api.investigations.delete,
    onSuccess: (_, id) => {
      // Asked for again if the browser's Back leads to it, and not while its page is still open.
      qc.invalidateQueries({ queryKey: ['investigation', id], refetchType: 'none' })
      qc.invalidateQueries({ queryKey: ['investigations'] })
      qc.invalidateQueries({ queryKey: ['brief'] })
      toast.success('Investigation deleted')
    },
    onError: (e) => toast.error(problemText(e, 'Could not delete it. Try again.')),
  })
}
