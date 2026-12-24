'use client'

import { FileUp } from 'lucide-react'
import { useRef, useState } from 'react'
import { toast } from 'sonner'

import { FormError } from '@/components/brief/form-error'
import { NeedsData } from '@/components/brief/needs-data'
import { action } from '@/components/shared/action'
import { FIELD } from '@/components/shared/field'
import { problemText, useDatasets } from '@/hooks/use-datasets'
import { useCheckDocument } from '@/hooks/use-documents'
import { api } from '@/lib/api'
import { cn } from '@/lib/utils'
import { exampleText } from './example'

const LIMIT = 20_000

/** Paste the text, or drop the file anywhere on the sheet. */
export function CheckForm() {
  const { data: datasets, isError, refetch } = useDatasets()
  const ready = datasets?.filter((d) => d.eda_status === 'done') ?? []
  const sample = ready.find((d) => d.is_sample)
  const [picked, setPicked] = useState('')
  const [text, setText] = useState('')
  const [example, setExample] = useState<'no' | 'loading' | 'shown'>('no')
  const [over, setOver] = useState(false)
  const file = useRef<HTMLInputElement>(null)
  const submit = useRef<HTMLButtonElement>(null)
  const check = useCheckDocument()
  const datasetId = picked || ready[0]?.id || ''
  const checking = check.isPending || check.isSuccess
  const none = datasets ? !ready.length : isError

  function send(f?: File) {
    if (f && datasetId && !checking) check.mutate({ datasetId, file: f })
  }

  async function showExample() {
    if (!sample) return
    setExample('loading')
    try {
      const written = exampleText((await api.datasets.get(sample.id)).pulse)
      if (!written) throw new Error('No figures to write about')
      setPicked(sample.id)
      setText(written)
      setExample('shown')
      requestAnimationFrame(() => submit.current?.focus())
    } catch (e) {
      setExample('no')
      toast.error(problemText(e, 'Could not write an example from the sample shop.'))
    }
  }

  return (
    <div>
      {!none && (
        <form
          onSubmit={(e) => {
            e.preventDefault()
            if (text.trim() && datasetId) check.mutate({ datasetId, text })
          }}
          // Only files. Words dragged from another window go into the field, as in any other.
          onDragOver={(e) => {
            if (!e.dataTransfer.types.includes('Files')) return
            e.preventDefault()
            setOver(true)
          }}
          onDragLeave={() => setOver(false)}
          onDrop={(e) => {
            if (!e.dataTransfer.types.includes('Files')) return
            e.preventDefault()
            setOver(false)
            send(e.dataTransfer.files[0])
          }}
          className={cn(
            'border border-ink bg-paper-card shadow-[6px_6px_0_#0A0A0A]',
            over && 'outline outline-2 outline-offset-4 outline-ink',
          )}
        >
          <label className="block">
            <span className="block px-5 pt-5 font-medium md:px-7">Text to check</span>
            <textarea
              value={text}
              onChange={(e) => {
                setText(e.target.value)
                setExample('no')
              }}
              maxLength={LIMIT}
              rows={8}
              placeholder="Paste an email, a board update or a page of a report. For example: Revenue in the West fell 12% in September, to 41,300."
              className="block w-full resize-y bg-transparent px-5 py-3 text-lg leading-relaxed placeholder:text-ink-mute focus:outline-none focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ink md:px-7"
            />
          </label>
          <div role="status" className="min-h-10 px-5 text-sm text-ink-mute md:px-7">
            {example === 'shown' ? (
              <p className="py-2.5">Three sentences about the sample shop. One of them is wrong. Press the button to find out which.</p>
            ) : text.length >= LIMIT ? (
              // The browser cuts a longer paste without a word.
              <p className="py-2.5 font-medium text-ink">Only the first 20,000 characters fit here. Anything after that is not checked.</p>
            ) : (
              sample && (
                <button type="button" onClick={showExample} disabled={example === 'loading'} className={action('quiet')}>
                  {example === 'loading' ? 'Writing one…' : 'Try it with an example'}
                </button>
              )
            )}
          </div>
          <div className="flex flex-wrap items-end gap-x-5 gap-y-4 border-t border-ink/20 p-5 md:px-7">
            <label className="min-w-0 flex-1 basis-52 text-sm font-medium">
              Check against
              <select className={FIELD} value={datasetId} disabled={!ready.length} onChange={(e) => setPicked(e.target.value)}>
                {!datasets && <option value="">Loading your datasets…</option>}
                {ready.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
              </select>
            </label>
            <input
              ref={file}
              type="file"
              accept=".pdf,.docx,.pptx,.txt,.md"
              className="sr-only"
              tabIndex={-1}
              aria-label="File to check"
              onChange={(e) => {
                send(e.target.files?.[0])
                e.target.value = ''
              }}
            />
            <button type="button" className={action('secondary')} disabled={checking || !datasetId} onClick={() => file.current?.click()}>
              <FileUp className="h-4 w-4" aria-hidden /> Use a file
            </button>
            <button ref={submit} type="submit" className={action()} disabled={checking || !text.trim() || !datasetId}>
              {checking ? 'Starting…' : 'Check the figures'}
            </button>
            <p className="basis-full text-sm leading-relaxed text-ink-mute">
              PDF, Word, PowerPoint or plain text, up to 20,000 characters. The AI gets your wording with every figure
              blanked out. Dates and whole numbers up to 12 are read as wording, so they are not blanked or checked.
            </p>
          </div>
        </form>
      )}
      {none && (
        <div className="border border-ink bg-paper-card p-6 shadow-[6px_6px_0_#0A0A0A] md:p-10">
          {datasets ? (
            <>
              <p className="mb-6 max-w-lg text-lg leading-relaxed text-ink-mute">
                Paste an email or a report here and every figure in it is compared with your own data.
              </p>
              <NeedsData className="text-lg" />
            </>
          ) : (
            <FormError onRetry={() => refetch()}>Your datasets did not load. The server may be waking up.</FormError>
          )}
        </div>
      )}
    </div>
  )
}
