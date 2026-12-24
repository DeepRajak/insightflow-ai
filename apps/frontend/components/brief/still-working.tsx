'use client'

import { useEffect, useState } from 'react'

import { action } from '@/components/shared/action'
import { pollAgain } from '@/hooks/poll'

/** After a minute, says that this is slow and offers a way to look again. Takes no room until then. */
export function StillWorking({ onCheck, checking }: { onCheck: () => void; checking: boolean }) {
  const [slow, setSlow] = useState(false)
  useEffect(() => {
    const timer = setTimeout(() => setSlow(true), 60_000)
    return () => clearTimeout(timer)
  }, [])
  return (
    <div role="status">
      {slow && (
        <p className="mt-4 flex flex-wrap items-center gap-x-5 text-ink-mute">
          This is taking longer than usual.
          <button
            type="button"
            onClick={() => {
              pollAgain()
              onCheck()
            }}
            disabled={checking}
            className={action('quiet')}
          >
            {checking ? 'Checking…' : 'Check again'}
          </button>
        </p>
      )}
    </div>
  )
}
