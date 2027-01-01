'use client'

import { Upload } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'

import { action } from '@/components/shared/action'
import { api } from '@/lib/api'
import { cn, formatBytes } from '@/lib/utils'
import { FILE_TYPES, useMostMB, useUpload } from './use-upload'

/** Drop a file or choose one. It keeps its height in every state. */
export function Dropzone({ onUploaded, quiet, className }: {
  onUploaded: (datasetId: string) => void
  /** Something else on the page is the main thing to do. */
  quiet?: boolean
  className?: string
}) {
  const picker = useRef<HTMLInputElement>(null)
  const [over, setOver] = useState(false)
  const most = useMostMB()
  const { file, sent, problem, start, busy, canRetry } = useUpload(api.datasets.upload, (made) => {
    toast.success('Uploaded. Reading the data now.')
    onUploaded(made.dataset_id)
  })

  // A file dropped beside the box would otherwise open in the browser and lose the page.
  useEffect(() => {
    const stop = (e: Event) => e.preventDefault()
    document.addEventListener('dragover', stop)
    document.addEventListener('drop', stop)
    return () => {
      document.removeEventListener('dragover', stop)
      document.removeEventListener('drop', stop)
    }
  }, [])

  const choose = () => picker.current?.click()

  return (
    <div
      onDragOver={() => {
        if (!busy) setOver(true)
      }}
      onDragLeave={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOver(false)
      }}
      onDrop={(e) => {
        setOver(false)
        const files = e.dataTransfer.files
        if (busy || !files.length) return
        if (files.length > 1) toast.error('Drop one file at a time.')
        else start(files[0])
      }}
      className={cn(
        'grid min-h-[13.5rem] content-center border-2 border-dashed p-5 transition-colors sm:p-8',
        over ? 'border-ink bg-paper-soft' : 'border-ink/35 bg-paper-card',
        className,
      )}
    >
      <input
        ref={picker}
        type="file"
        accept={FILE_TYPES}
        className="sr-only"
        tabIndex={-1}
        aria-label="File to upload"
        onChange={(e) => {
          const chosen = e.target.files?.[0]
          e.target.value = ''
          if (chosen) start(chosen)
        }}
      />
      {busy && file ? (
        <div>
          <h3 className="heading-display break-words text-2xl">{file.name}</h3>
          <SendProgress sent={sent ?? 0} className="mt-4 max-w-md" />
          {/* The bar above already tells a screen reader how far it is. Only the end is worth interrupting for. */}
          <p className="tabular mt-2 text-sm text-ink-mute">
            {(sent ?? 0) < 1 && `Sent ${Math.floor((sent ?? 0) * 100)}% of ${formatBytes(file.size)}`}
            <span role="status">{sent === 1 && 'All of it is sent. The server is saving it.'}</span>
          </p>
        </div>
      ) : problem && file ? (
        <div>
          <h3 className="heading-display break-words text-2xl">{file.name} was not uploaded</h3>
          <p role="alert" className="mt-2 max-w-xl leading-relaxed">{problem}</p>
          <div className="mt-4 flex flex-wrap items-center gap-x-5 gap-y-2">
            {canRetry && <button type="button" onClick={() => start(file)} className={action()}>Try again</button>}
            <button type="button" onClick={choose} className={action(canRetry ? 'quiet' : 'secondary')}>Choose another file</button>
          </div>
        </div>
      ) : (
        <div>
          <h3 className="heading-display text-2xl">{over ? 'Let go to upload it' : 'Drop a file here'}</h3>
          <p className="mt-1.5 leading-relaxed text-ink-mute">CSV, Excel or Parquet, up to {most} MB.</p>
          <button type="button" onClick={choose} className={action(quiet ? 'secondary' : 'primary', 'mt-4')}>
            <Upload className="h-4 w-4" aria-hidden /> Choose a file
          </button>
          <p className="mt-4 max-w-md text-sm text-ink-mute">
            Works best with one row per sale, order or event, a date column and at least one number.
          </p>
        </div>
      )}
    </div>
  )
}

function SendProgress({ sent, className }: { sent: number; className?: string }) {
  return (
    <div
      role="progressbar"
      aria-label="Upload"
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={Math.floor(sent * 100)}
      className={cn('h-2.5 border border-ink bg-paper-card', className)}
    >
      <div className="h-full origin-left bg-ink transition-transform motion-reduce:transition-none" style={{ transform: `scaleX(${sent})` }} />
    </div>
  )
}
