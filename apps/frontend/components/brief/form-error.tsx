import { action } from '@/components/shared/action'

/** Inside a form or dialog: something it needs did not load, and a way to ask again. */
export function FormError({ children, onRetry }: { children: React.ReactNode; onRetry: () => void }) {
  return (
    <div role="alert" className="border-l-2 border-ink pl-4">
      <p>{children}</p>
      <button type="button" onClick={onRetry} className={action('small', 'mt-3')}>Try again</button>
    </div>
  )
}
