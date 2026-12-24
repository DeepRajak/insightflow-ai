'use client'

import { useQuery } from '@tanstack/react-query'

import { api, ApiError } from '@/lib/api'

/** Which ways of signing in this server supports. Keeps asking for a minute, since it may be asleep. */
export function useAuthOptions() {
  return useQuery({
    queryKey: ['auth', 'options'],
    queryFn: api.auth.options,
    staleTime: Infinity,
    retry: (failures, error) => !(error instanceof ApiError && error.status < 500) && failures < 12,
    retryDelay: 5000,
  })
}
