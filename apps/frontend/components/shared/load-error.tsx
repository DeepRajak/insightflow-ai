import { action } from './action'

/** Shown when a list could not be fetched, so an outage never looks like an empty account. */
export function LoadError({ what, onRetry }: { what: string; onRetry: () => void }) {
  return (
    <div role="alert" className="max-w-2xl border-l-2 border-ink pl-5">
      <h2 className="heading-display text-2xl">Could not load {what}</h2>
      <p className="mt-2 leading-relaxed text-ink-mute">Nothing is lost. The server may still be waking up.</p>
      <button type="button" onClick={onRetry} className={action('secondary', 'mt-5')}>Try again</button>
    </div>
  )
}
