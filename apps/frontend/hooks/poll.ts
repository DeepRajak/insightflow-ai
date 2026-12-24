import { getWorkspaceId } from '@/lib/api'

const MINUTE = 60_000

/** What each query is waiting for, and since when. */
let waiting = new WeakMap<object, { on: string; since: number }>()

/** Someone pressed "Check again", so every clock starts over with the next answer. */
export function pollAgain() {
  waiting = new WeakMap()
}

/**
 * How long to wait before asking again: `fast` for a minute, ten seconds after that, and not at all
 * after fifteen: one job may take eight, and jobs wait for each other. `on` names what is running, and is
 * empty when nothing is. A new name starts the clock again.
 */
export function pollWhile(query: object, on: string, fast = 3000): number | false {
  if (!on) {
    waiting.delete(query)
    return false
  }
  let entry = waiting.get(query)
  if (entry?.on !== on) {
    entry = { on, since: Date.now() }
    waiting.set(query, entry)
  }
  const waited = Date.now() - entry.since
  return waited < MINUTE ? fast : waited < 15 * MINUTE ? 10_000 : false
}

/** Lists belong to a workspace, so their keys name it. */
export const workspaceKey = () => getWorkspaceId() ?? 'own'
