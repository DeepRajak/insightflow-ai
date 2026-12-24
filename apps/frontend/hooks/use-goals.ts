'use client'

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'

import { api } from '@/lib/api'

import { workspaceKey } from './poll'
import { problemText } from './use-datasets'

export function useGoals() {
  return useQuery({ queryKey: ['goals', workspaceKey()], queryFn: api.goals.list })
}

export function useGoalOptions(datasetId: string) {
  return useQuery({
    queryKey: ['goal-options', datasetId],
    queryFn: () => api.datasets.goalOptions(datasetId),
    enabled: Boolean(datasetId),
  })
}

function useGoalChange<T, R>(mutationFn: (input: T) => Promise<R>, done: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['goals'] })
      qc.invalidateQueries({ queryKey: ['brief'] })
      toast.success(done)
    },
    onError: (e) => toast.error(problemText(e, 'That did not save. Try again.')),
  })
}

export const useCreateGoal = () => useGoalChange(api.goals.create, 'Goal set')
export const useUpdateGoal = () =>
  useGoalChange(({ id, target }: { id: string; target: number }) => api.goals.update(id, target), 'Goal changed')
export const useDeleteGoal = () => useGoalChange(api.goals.delete, 'Goal deleted')
