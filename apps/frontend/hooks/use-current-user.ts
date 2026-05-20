'use client'

import { useQuery } from '@tanstack/react-query'
import { api, getAccessToken } from '@/lib/api'

/**
 * useCurrentUser — single source of truth for the authenticated user.
 *
 * Returns { user, isLoading, isAuthed } so callers don't have to combine
 * "do I have a token" + "did /auth/me succeed" themselves.
 */
export function useCurrentUser() {
  const enabled = typeof window !== 'undefined' && Boolean(getAccessToken())

  const query = useQuery({
    queryKey: ['auth', 'me'],
    queryFn: api.auth.me,
    enabled,
    staleTime: 5 * 60_000,
    retry: false,
  })

  return {
    user: query.data ?? null,
    isLoading: enabled && query.isLoading,
    isAuthed: Boolean(query.data),
    error: query.error,
  }
}
