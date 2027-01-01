import { useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'

import { useCurrentUser } from '@/hooks/use-current-user'
import { problemText } from '@/hooks/use-datasets'
import { formatBytes } from '@/lib/utils'

/** Have to match MAX_UPLOAD_MB and GUEST_UPLOAD_MB in the API's settings. */
const MAX_UPLOAD_MB = 10
const DEMO_UPLOAD_MB = 3
export const useMostMB = () => (useCurrentUser().isGuest ? DEMO_UPLOAD_MB : MAX_UPLOAD_MB)
export const FILE_TYPES = '.csv,.xlsx,.xls,.parquet'

function problemWith(file: File, most: number): string | null {
  if (!FILE_TYPES.split(',').some((type) => file.name.toLowerCase().endsWith(type))) {
    return 'InsightFlow reads CSV, Excel and Parquet files. Save it as one of those first.'
  }
  if (file.size > most * 1024 * 1024) {
    if (most < MAX_UPLOAD_MB) {
      return `It is ${formatBytes(file.size)}, and the demo takes files up to ${most} MB. With an account it is ${MAX_UPLOAD_MB} MB.`
    }
    return `It is ${formatBytes(file.size)}, and files can be up to ${most} MB. Try fewer columns, a shorter period, or a Parquet copy.`
  }
  return file.size ? null : 'It is empty.'
}

/** Send one file. The file stays chosen when something goes wrong, so it can be sent again. */
export function useUpload<T>(
  send: (file: File, onSent: (share: number) => void) => Promise<T>,
  onDone: (result: T) => void,
) {
  const most = useMostMB()
  const [file, setFile] = useState<File | null>(null)
  /** How much has left this computer, 0 to 1. Null when nothing is being sent. */
  const [sent, setSent] = useState<number | null>(null)
  const [problem, setProblem] = useState<string | null>(null)
  const here = useRef(true)
  useEffect(() => {
    here.current = true
    return () => {
      here.current = false
    }
  }, [])

  async function start(next: File) {
    const wrong = problemWith(next, most)
    setFile(next)
    setProblem(wrong)
    if (wrong) return
    setSent(0)
    try {
      const result = await send(next, setSent)
      setFile(null)
      onDone(result)
    } catch (e) {
      const why = problemText(e, 'The upload did not finish.')
      setProblem(why)
      // The page is gone, and with it the place that would have said so.
      if (!here.current) toast.error(`${next.name} was not uploaded. ${why}`)
    } finally {
      setSent(null)
    }
  }

  return {
    file, sent, problem, start,
    busy: sent !== null,
    /** Sending it again can help. A file that is too large stays too large. */
    canRetry: Boolean(file && problem && !problemWith(file, most)),
  }
}
