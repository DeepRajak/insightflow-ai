'use client'

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useRouter } from 'next/navigation'
import { toast } from 'sonner'

import { api } from '@/lib/api'

import { pollWhile, workspaceKey } from './poll'
import { problemText } from './use-datasets'

export function useDocuments() {
  return useQuery({
    queryKey: ['documents', workspaceKey()],
    queryFn: api.documents.list,
    refetchInterval: (q) =>
      pollWhile(q, (q.state.data ?? []).filter((d) => d.status === 'running').map((d) => d.id).join()),
  })
}

/** Follows a check while its figures are filled in, then stops asking. */
export function useDocument(id: string) {
  return useQuery({
    queryKey: ['document', id],
    queryFn: () => api.documents.get(id),
    refetchInterval: (q) => pollWhile(q, q.state.data?.status === 'running' ? id : '', 1500),
  })
}

export function useCheckDocument() {
  const router = useRouter()
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ datasetId, text, title, file }: { datasetId: string; text?: string; title?: string; file?: File }) =>
      file ? api.documents.checkFile(datasetId, file) : api.documents.checkText({ dataset_id: datasetId, text: text ?? '', title }),
    onSuccess: (row) => {
      qc.invalidateQueries({ queryKey: ['documents'] })
      router.push(`/documents/${row.id}`)
    },
    onError: (e) => toast.error(problemText(e, 'Could not start the check. Try again.')),
  })
}

export function useDeleteDocument() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: api.documents.delete,
    onSuccess: (_, id) => {
      // Asked for again if the browser's Back leads to it, and not while its page is still open.
      qc.invalidateQueries({ queryKey: ['document', id], refetchType: 'none' })
      qc.invalidateQueries({ queryKey: ['documents'] })
      toast.success('Check deleted')
    },
    onError: (e) => toast.error(problemText(e, 'Could not delete it. Try again.')),
  })
}
