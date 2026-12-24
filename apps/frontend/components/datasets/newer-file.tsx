'use client'

import { useQueryClient } from '@tanstack/react-query'
import { Upload } from 'lucide-react'
import { useRef } from 'react'
import { toast } from 'sonner'

import { action } from '@/components/shared/action'
import { FILE_TYPES, useUpload } from '@/components/upload/use-upload'
import { loadStarted } from '@/hooks/use-datasets'
import { api } from '@/lib/api'

/** Swap in a newer version of the file. Put it in a wrapping flex row: a problem takes a row of its own. */
export function NewerFile({ id, disabled, label = 'Upload a newer file' }: { id: string; disabled?: boolean; label?: string }) {
  const qc = useQueryClient()
  const picker = useRef<HTMLInputElement>(null)
  const { file, sent, problem, start, busy, canRetry } = useUpload(
    (f, onSent) => api.datasets.replaceFile(id, f, onSent),
    () => {
      toast.success('Uploaded. Comparing it with the last one now.')
      loadStarted(qc, id)
    },
  )
  const off = disabled || busy
  return (
    <>
      <input
        ref={picker} type="file" accept={FILE_TYPES} className="sr-only" tabIndex={-1} aria-label="Newer file"
        onChange={(e) => {
          const chosen = e.target.files?.[0]
          e.target.value = ''
          if (chosen) start(chosen)
        }}
      />
      <button
        type="button"
        aria-disabled={off}
        onClick={() => !off && picker.current?.click()}
        className={action('small', 'min-w-[11rem] tabular')}
      >
        <Upload className="h-4 w-4" aria-hidden />
        {!busy ? label : (sent ?? 0) < 1 ? `Sending, ${Math.floor((sent ?? 0) * 100)}%` : 'Checking the file…'}
      </button>
      {problem && file && (
        <div role="alert" className="order-last basis-full border-l-2 border-ink pl-4">
          <p className="font-medium">{file.name} was not used</p>
          <p className="mt-0.5 max-w-xl text-ink-mute">{problem}</p>
          {canRetry && (
            <button type="button" onClick={() => start(file)} className={action('small', 'mt-3 min-h-10')}>Try again</button>
          )}
        </div>
      )}
    </>
  )
}
