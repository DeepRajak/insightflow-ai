'use client'

import { useCallback, useState } from 'react'
import { useDropzone } from 'react-dropzone'
import { Loader2, Upload } from 'lucide-react'
import { motion } from 'framer-motion'
import { toast } from 'sonner'

import { api, ApiError } from '@/lib/api'
import { cn, formatBytes } from '@/lib/utils'

interface Props {
  onUploaded?: (datasetId: string) => void
  /** Show inline (mini) or hero (large) variant */
  variant?: 'hero' | 'inline'
}

export function Dropzone({ onUploaded, variant = 'hero' }: Props) {
  const [uploading, setUploading] = useState(false)
  const [progress, setProgress] = useState<{ name: string; size: number } | null>(null)

  const onDrop = useCallback(
    async (files: File[]) => {
      const f = files[0]
      if (!f) return
      setUploading(true)
      setProgress({ name: f.name, size: f.size })
      const tid = toast.loading(`Uploading ${f.name}…`)
      try {
        const res = await api.datasets.upload(f)
        toast.success('Upload complete — analysis started', { id: tid })
        onUploaded?.(res.dataset_id)
      } catch (err) {
        toast.error(err instanceof ApiError ? err.message : 'Upload failed', { id: tid })
      } finally {
        setUploading(false)
        setProgress(null)
      }
    },
    [onUploaded],
  )

  const { getRootProps, getInputProps, isDragActive, open } = useDropzone({
    onDrop,
    accept: {
      'text/csv': ['.csv'],
      'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': ['.xlsx'],
      'application/vnd.ms-excel': ['.xls'],
      'application/octet-stream': ['.parquet'],
    },
    maxFiles: 1,
    noClick: true,
    noKeyboard: true,
    disabled: uploading,
  })

  if (variant === 'inline') {
    return (
      <button
        type="button"
        onClick={open}
        disabled={uploading}
        className="group inline-flex items-center gap-2 border border-foreground/30 bg-paper-card px-4 py-2 font-mono text-[10px] uppercase tracking-[0.18em] transition-all hover:border-vermillion hover:bg-foreground hover:text-background disabled:opacity-50"
      >
        <input {...getInputProps()} />
        {uploading ? <Loader2 className="h-3 w-3 animate-spin" /> : <Upload className="h-3 w-3" />}
        {uploading ? 'Uploading…' : 'Upload file'}
      </button>
    )
  }

  return (
    <div
      {...getRootProps()}
      onClick={open}
      className={cn(
        'group relative cursor-pointer border-2 border-dashed p-10 transition-all',
        isDragActive
          ? 'border-vermillion bg-vermillion/5 shadow-[6px_6px_0_rgba(210,57,30,0.2)]'
          : 'border-foreground/25 bg-paper-soft hover:border-foreground/60 hover:bg-paper-card',
      )}
    >
      <input {...getInputProps()} />

      {/* Paper-grain backdrop */}
      <div className="grain pointer-events-none absolute inset-0 opacity-30" />

      <div className="relative text-center">
        <motion.div
          animate={isDragActive ? { y: -4 } : { y: 0 }}
          className="mx-auto grid h-14 w-14 place-items-center border border-foreground/30 bg-paper-card text-vermillion"
        >
          {uploading ? <Loader2 className="h-6 w-6 animate-spin" /> : <Upload className="h-6 w-6" />}
        </motion.div>

        <h3
          className="mt-5 font-serif text-2xl font-light italic leading-tight tracking-tightest"
          style={{ fontVariationSettings: '"opsz" 144' }}
        >
          {uploading
            ? 'Receiving the file…'
            : isDragActive
              ? 'Release to file the document'
              : 'Drop a dataset here'}
        </h3>

        <p className="mx-auto mt-2 max-w-md font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
          CSV · XLSX · XLS · Parquet — up to 100 MB
        </p>

        {progress && (
          <p className="mt-3 font-mono text-xs uppercase tracking-[0.12em] text-vermillion">
            {progress.name} · {formatBytes(progress.size)}
          </p>
        )}

        {!uploading && (
          <p className="mt-4 font-mono text-[10px] uppercase tracking-[0.18em]">
            <span className="text-muted-foreground">or</span>{' '}
            <span className="link text-foreground">click to browse</span>
          </p>
        )}
      </div>
    </div>
  )
}
