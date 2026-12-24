import { action } from '@/components/shared/action'
import { cn } from '@/lib/utils'

/** Questions to press instead of type. Each is sent exactly as it reads. */
export function SuggestedQuestions({ questions, onPick, disabled, large = false }: {
  questions: string[]
  onPick: (question: string) => void
  disabled?: boolean
  large?: boolean
}) {
  return (
    <ul className={cn('flex flex-wrap gap-2', large && 'grid gap-3 sm:grid-cols-2')}>
      {questions.map((q) => (
        <li key={q} className="flex">
          <button
            type="button"
            disabled={disabled}
            onClick={() => onPick(q)}
            className={action('small', cn('justify-start text-left', large && 'w-full px-4 py-3.5 text-base'))}
          >
            {q}
          </button>
        </li>
      ))}
    </ul>
  )
}
