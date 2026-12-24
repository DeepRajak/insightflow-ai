import { Check } from 'lucide-react'

/** What an answer looks like, for someone who has nothing to ask about yet. */
export function ExampleAnswer({ className }: { className?: string }) {
  return (
    <figure className={className}>
      <figcaption className="mb-3 text-sm text-ink-mute">An example, from a made-up shop</figcaption>
      <div className="border border-ink bg-paper-card p-5 shadow-[8px_8px_0_#0A0A0A] sm:p-7">
        <p className="text-lg font-medium">How much did we sell in November?</p>
        <p className="tabular mt-5 text-5xl font-semibold">124,218</p>
        <p className="mt-3 text-xl leading-snug">Revenue in November was 124,218.</p>
        <div className="mt-5 border-t border-ink/20 pt-4 text-sm">
          <p className="flex gap-2.5"><Check className="mt-0.5 h-4 w-4 shrink-0 text-forest" aria-hidden /> The figure in this answer was found in the result.</p>
          <p className="mt-4 font-medium">The query</p>
          <pre className="mt-2 whitespace-pre-wrap break-words border border-ink/20 bg-paper-soft p-3 font-mono text-xs leading-relaxed">
            {"SELECT SUM(revenue)\nFROM data\nWHERE order_date >= DATE '2026-11-01'\n  AND order_date < DATE '2026-12-01'"}
          </pre>
        </div>
      </div>
    </figure>
  )
}
