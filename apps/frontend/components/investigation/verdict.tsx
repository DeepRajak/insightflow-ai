import type { Verdict } from '@/lib/api'
import { cn } from '@/lib/utils'

export const VERDICT: Record<Verdict, { label: string; meaning: string }> = {
  solid: { label: 'Checks passed', meaning: 'None of the checks below raised a doubt, which does not prove the finding right.' },
  caution: { label: 'Take care', meaning: 'The change is real in the data, but at least one check raised a doubt or could not be made.' },
  noise: { label: 'Could be noise', meaning: 'A move of this size is within what this measure normally does.' },
  flat: { label: 'No change', meaning: 'The two periods came out the same.' },
}

/** A rubber stamp. Used large on the write-up and small in lists. Red only when a check raised a doubt. */
export function VerdictStamp({ verdict, large = false }: { verdict: Verdict; large?: boolean }) {
  return (
    <span
      className={cn(
        'inline-block whitespace-nowrap border-2 font-semibold',
        verdict === 'caution' ? 'border-vermillion text-vermillion-ink' : verdict === 'solid' ? 'border-ink text-ink' : 'border-ink/60 text-ink-mute',
        large ? 'heading-display -rotate-[4deg] border-[3px] px-4 py-2 text-2xl' : 'px-2 py-0.5 text-xs',
      )}
    >
      {VERDICT[verdict].label}
    </span>
  )
}
