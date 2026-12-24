export type SaveState = 'saved' | 'saving' | 'failed'

/**
 * Saves one document. Only one request is out at a time and it always carries the newest version,
 * so a slow save cannot overwrite a later edit, and an edit made during a save is sent after it.
 */
export function createSaver<T>(
  send: (value: T) => Promise<unknown>,
  report: (state: SaveState, error?: unknown) => void,
  wait = 800,
) {
  let latest: T
  let unsent = false
  let closed = false
  let busy: Promise<void> | null = null
  let timer: ReturnType<typeof setTimeout> | undefined

  async function run() {
    try {
      while (unsent) {
        unsent = false
        await send(latest)
      }
      busy = null
      report('saved')
    } catch (error) {
      busy = null
      if (closed) return
      unsent = true
      report('failed', error)
    }
  }

  /** Send what is waiting now. Resolves to true when everything is saved. */
  async function flush(): Promise<boolean> {
    clearTimeout(timer)
    if (!busy && unsent) {
      report('saving')
      busy = run()
    }
    await busy
    return !unsent
  }

  return {
    change(value: T, now = false) {
      if (closed) return
      latest = value
      unsent = true
      report('saving')
      clearTimeout(timer)
      if (now) void flush()
      else timer = setTimeout(() => void flush(), wait)
    },
    flush,
    /** Nothing waiting and nothing on its way. */
    idle: () => !busy && !unsent,
    /** Leave out what is waiting, because a newer version takes its place. */
    forget() {
      clearTimeout(timer)
      unsent = false
      report('saved')
    },
    /** Forget what is waiting, because the document is gone. */
    drop() {
      clearTimeout(timer)
      closed = true
      unsent = false
    },
  }
}
