import Link from 'next/link'

import { action } from '@/components/shared/action'

/** Takes the place of a form that a demo cannot use. `to` finishes the sentence. */
export function NeedsAccount({ to }: { to: string }) {
  return (
    <div className="max-w-xl border-l-2 border-ink/40 pl-4">
      <p className="leading-relaxed">Create an account to {to}. What is in this demo comes with you.</p>
      <Link href="/settings" className={action('secondary', 'mt-4')}>Create an account</Link>
    </div>
  )
}
