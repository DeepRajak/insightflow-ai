'use client'

import { useQuery } from '@tanstack/react-query'

import { api, getAccessToken, getWorkspaceId, setWorkspaceId, type Role } from '@/lib/api'

const RANK: Record<Role, number> = { viewer: 0, editor: 1, admin: 2, owner: 3 }

/** The open workspace and what this person may do in it. The API decides; this only hides dead ends. */
export function useWorkspace() {
  const { data } = useQuery({
    queryKey: ['workspaces'],
    queryFn: api.workspaces.list,
    enabled: typeof window !== 'undefined' && Boolean(getAccessToken()),
    staleTime: 5 * 60_000,
  })
  const wanted = getWorkspaceId()
  const current = data?.find((w) => w.id === wanted) ?? data?.[0] ?? null
  const can = (role: Role) => Boolean(current && RANK[current.role] >= RANK[role])
  return { all: data ?? [], current, role: current?.role ?? null, canEdit: can('editor'), canManage: can('admin') }
}

/** A full load, so nothing from the last workspace is left in memory. */
export function openWorkspace(id: string) {
  setWorkspaceId(id)
  window.location.assign('/dashboard')
}
