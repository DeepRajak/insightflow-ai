'use client'

import { useState } from 'react'

import { action } from '@/components/shared/action'
import { FIELD } from '@/components/shared/field'
import { useSaveNotes } from '@/hooks/use-datasets'
import { cn } from '@/lib/utils'
import { Explained } from './section'

/** Rules only people know, such as "revenue excludes refunds". They go into every AI question. */
export function Rules({ id, saved, canEdit }: { id: string; saved: string; canEdit: boolean }) {
  /** What was typed here. Null while it is still what is saved. */
  const [draft, setDraft] = useState<string | null>(null)
  const text = draft ?? saved
  const save = useSaveNotes(id)
  return (
    <Explained about={<p>Tell InsightFlow what the columns do not say. It reads this before every question.</p>}>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          // Someone may have typed on while it was being saved.
          save.mutate(text, { onSuccess: ({ notes }) => setDraft((now) => (now === text ? notes ?? '' : now)) })
        }}
      >
        <label className="text-sm font-medium">
          Your rules
          <textarea
            value={text}
            onChange={(e) => setDraft(e.target.value)}
            readOnly={!canEdit}
            maxLength={4000}
            rows={4}
            placeholder={canEdit ? "Our financial year starts in April. Ignore orders with status 'test'." : 'Nobody has written any yet.'}
            className={cn(FIELD, 'p-4 font-normal leading-relaxed placeholder:text-ink-mute sm:text-base')}
          />
        </label>
        {canEdit && (
          <button type="submit" disabled={save.isPending || text === saved} className={action('secondary', 'mt-3')}>
            {save.isPending ? 'Saving…' : 'Save rules'}
          </button>
        )}
      </form>
    </Explained>
  )
}
