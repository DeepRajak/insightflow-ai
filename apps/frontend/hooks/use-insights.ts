'use client'

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'
import { toast } from 'sonner'

import { api, getAccessToken, getWorkspaceId, signedInAs, type Brief } from '@/lib/api'

import { workspaceKey } from './poll'
import { problemText } from './use-datasets'

/**
 * When the Brief was last read in this workspace. Only what was found after that counts as new.
 * Someone's own workspace goes by their id, so a second account on this browser starts afresh.
 */
const seenKey = () => `ifa_seen_${getWorkspaceId() ?? signedInAs() ?? 'own'}`
const seen = () => localStorage.getItem(seenKey())

/** How many findings are new since the Brief was last open. Shown beside "Brief" in the menu. */
export function useNewFindings(): number {
  const { data } = useQuery({
    queryKey: ['insights', workspaceKey(), 'count'],
    queryFn: () => api.insights.unreadCount(seen()),
    enabled: Boolean(getAccessToken()),
    refetchInterval: 5 * 60_000,
  })
  return data?.count ?? 0
}

/** For the Brief: once it is on the page, what it shows is no longer new. */
export function useBriefSeen(brief: Brief | undefined) {
  const qc = useQueryClient()
  const at = brief?.generated_at
  useEffect(() => {
    if (!at || at <= (seen() ?? '')) return
    localStorage.setItem(seenKey(), at)
    const queryKey = ['insights', workspaceKey(), 'count']
    // An answer already on its way was counted from the time before.
    void qc.cancelQueries({ queryKey }).then(() => qc.setQueryData(queryKey, { count: 0 }))
  }, [at, qc])
}

/** The next story moves up at once. The server's own order follows. */
function without(brief: Brief | undefined, id: string): Brief | undefined {
  if (!brief) return brief
  const [lead = null, ...stories] = [brief.lead, ...brief.stories].filter((s) => s && s.id !== id) as Brief['stories']
  return { ...brief, lead, stories }
}

/** Takes a finding off the Brief at once, and offers it back. */
function usePutAway<T extends { id: string }, R>(send: (input: T) => Promise<R>, said: (result: R) => string) {
  const qc = useQueryClient()
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ['brief'] })
    qc.invalidateQueries({ queryKey: ['insights'] })
  }
  const restore = (id: string) =>
    api.insights.restore(id).then(refresh, (e) => toast.error(problemText(e, 'Could not bring it back. Try again.')))

  return useMutation({
    mutationFn: send,
    onSuccess: async (result, { id }) => {
      // An answer already on its way would put it back.
      await qc.cancelQueries({ queryKey: ['brief'] })
      qc.setQueriesData<Brief>({ queryKey: ['brief'] }, (brief) => without(brief, id))
      refresh()
      toast(said(result), { duration: 8000, action: { label: 'Undo', onClick: () => restore(id) } })
    },
    onError: (e) => toast.error(problemText(e, 'That did not save. Try again.')),
  })
}

export const useDismissInsight = () => usePutAway(({ id }: { id: string }) => api.insights.dismiss(id), () => 'Dismissed')

export function useSnoozeInsight() {
  return usePutAway(
    ({ id, days }: { id: string; days: number }) => api.insights.snooze(id, days),
    ({ until }) =>
      `Snoozed until ${new Date(until).toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long' })}`,
  )
}
