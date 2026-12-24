'use client'

import { Download } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'

import { action } from '@/components/shared/action'
import { api, ApiError } from '@/lib/api'

const EVERY = 1500
/** One PDF may take four minutes, and they are made one at a time. */
const LONG = 90_000
const NO_REASON = 'The PDF could not be made.'
/** The server tried and says why not, in a sentence for the reader. */
class NotMade extends Error {}

/** Makes the PDF, waits for it, and downloads it. A second press downloads the same one. Give it a `key` that changes with what is printed. */
export function PdfButton({ investigationId }: { investigationId: string }) {
  const [state, setState] = useState<'ready' | 'making' | 'failed'>('ready')
  const [problem, setProblem] = useState('')
  const made = useRef<string | null>(null)
  const here = useRef(true)
  useEffect(() => {
    here.current = true
    return () => {
      here.current = false
    }
  }, [])

  async function make(): Promise<string> {
    let report = await api.reports.create({ investigation_id: investigationId })
    const started = Date.now()
    // This ends: the server calls a report failed once it has taken too long.
    while (report.status === 'generating' && here.current) {
      const slow = Date.now() - started > LONG
      if (slow) setProblem('This is taking longer than usual. Stay on this page and it downloads by itself.')
      await new Promise((r) => setTimeout(r, slow ? 10_000 : EVERY))
      report = await api.reports.get(report.id)
    }
    if (report.status !== 'done') throw new NotMade(report.error ?? NO_REASON)
    return report.id
  }

  async function download() {
    setState('making')
    setProblem('')
    try {
      made.current ??= await make()
      const { url } = await api.reports.downloadUrl(made.current)
      if (!here.current) return
      window.location.assign(url)
      setProblem('')
      setState('ready')
    } catch (e) {
      made.current = null
      // A 409 says what stands in the way, and trying again would not change it. Nor would it after a
      // failure, unless the server's reason ends in "again."
      const blocked = (e instanceof ApiError && e.status === 409) || (e instanceof NotMade && !/\bagain\.$/i.test(e.message))
      setProblem(e instanceof ApiError || e instanceof NotMade ? e.message : NO_REASON)
      setState(blocked ? 'ready' : 'failed')
    }
  }

  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
      <button type="button" onClick={download} disabled={state === 'making'} className={action('small')}>
        <Download className="h-3.5 w-3.5" aria-hidden />
        {state === 'making' ? 'Making the PDF…' : state === 'failed' ? 'Try the PDF again' : 'Download PDF'}
      </button>
      <span role="status" className="max-w-sm text-sm text-ink">{problem}</span>
    </div>
  )
}
