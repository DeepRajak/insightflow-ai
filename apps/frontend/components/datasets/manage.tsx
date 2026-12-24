'use client'

import { useRouter } from 'next/navigation'
import { useRef, useState } from 'react'

import { action } from '@/components/shared/action'
import { DeleteDialog } from '@/components/shared/delete-dialog'
import { isReading, useDatasetUses, useDeleteDataset, useReload } from '@/hooks/use-datasets'
import type { DatasetDetail } from '@/lib/api'
import { hasFigures, sourceOf } from './facts'
import { NewerFile } from './newer-file'
import { Rename } from './rename'
import { Section } from './section'
import { lossOf } from './uses'

/** The things done rarely. */
export function Manage({ data }: { data: DatasetDetail }) {
  const { id, name } = data
  const [asking, setAsking] = useState(false)
  const opener = useRef<HTMLButtonElement>(null)
  const uses = useDatasetUses(id)
  const remove = useDeleteDataset()
  const reload = useReload(id)
  const router = useRouter()
  const reading = isReading(data)
  return (
    <Section id="manage" title="Manage">
      <div className="flex flex-wrap items-center gap-3 border-t border-ink/20 pt-5">
        <Rename id={id} name={name} />
        {!sourceOf(data).connected && hasFigures(data) && (
          <button type="button" onClick={() => reload.mutate()} disabled={reading || reload.isPending} className={action('small')}>
            {reload.isPending ? 'Starting…' : 'Read the file again'}
          </button>
        )}
        {data.is_sample && <NewerFile id={id} disabled={reading} label="Upload another version" />}
        <button ref={opener} type="button" onClick={() => setAsking(true)} className={action('small', 'sm:ml-auto')}>Delete this dataset</button>
      </div>
      <DeleteDialog
        open={asking}
        onClose={() => {
          setAsking(false)
          // The dialog has no trigger of its own to go back to.
          requestAnimationFrame(() => opener.current?.focus())
        }}
        pending={remove.isPending || remove.isSuccess}
        title={`Delete ${name}?`}
        description={`${lossOf(uses)} This cannot be undone.`}
        onConfirm={() => remove.mutate(id, { onSuccess: () => router.replace('/datasets') })}
      />
    </Section>
  )
}
