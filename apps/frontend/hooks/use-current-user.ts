'use client'

import { useQuery } from '@tanstack/react-query'
import { api, getAccessToken } from '@/lib/api'

/**
 * Who is signed in. `isAuthed` is true once the API has confirmed it; a stored token alone may be old.
 */
export function useCurrentUser() {
  const enabled = typeof window !== 'undefined' && Boolean(getAccessToken())

  const query = useQuery({
    queryKey: ['auth', 'me'],
    queryFn: api.auth.me,
    enabled,
    staleTime: 5 * 60_000,
  })

  return {
    user: query.data ?? null,
    isLoading: enabled && query.isLoading,
    isAuthed: Boolean(query.data),
    error: query.error,
    refetch: query.refetch,
  }
}
