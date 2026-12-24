import { FIELD } from '@/components/shared/field'
import { cn } from '@/lib/utils'

/** Below this many rows a list is quicker to read than to filter. */
export const ENOUGH_TO_FILTER = 6

export interface Choice {
  label: string
  value: string
  onChange: (value: string) => void
  options: Array<{ value: string; label: string }>
}

/** A search box and a few selects above a list, with how many rows are left. */
export function ListTools({
  search,
  onSearch,
  hint,
  choices = [],
  shown,
  total,
}: {
  search: string
  onSearch: (value: string) => void
  hint: string
  choices?: Choice[]
  shown: number
  total: number
}) {
  return (
    <div role="search" className="flex flex-wrap items-end gap-4">
      <label className="w-full text-sm font-medium sm:w-72">
        Search
        <input type="search" value={search} onChange={(e) => onSearch(e.target.value)} placeholder={hint} className={FIELD} />
      </label>
      {choices.map((c) => (
        <label key={c.label} className="min-w-0 flex-1 text-sm font-medium sm:max-w-56">
          {c.label}
          <select value={c.value} onChange={(e) => c.onChange(e.target.value)} className={cn(FIELD, 'truncate')}>
            {c.options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
        </label>
      ))}
      <p role="status" className="w-full text-sm text-ink-mute sm:ml-auto sm:w-auto sm:pb-3">
        {shown < total ? `${shown} of ${total}` : `${total} in all`}
      </p>
    </div>
  )
}

/** Shown when a search leaves nothing, so it never looks like an empty list. */
export function NoMatch({ onClear }: { onClear: () => void }) {
  return (
    <div className="py-8">
      <p>Nothing matches that.</p>
      <button type="button" onClick={onClear} className="mt-2 min-h-10 text-sm text-ink-mute underline decoration-ink/30 underline-offset-4 hover:text-ink">
        Clear the search
      </button>
    </div>
  )
}
