import { workspaceKey } from '@/hooks/poll'

const key = () => `ifa_last_dataset:${workspaceKey()}`

/** The dataset someone last asked about on this device, so /ask opens on it. */
export function lastDataset(): string | null {
  try {
    return localStorage.getItem(key())
  } catch {
    return null
  }
}

export function rememberDataset(id: string) {
  try {
    localStorage.setItem(key(), id)
  } catch {
    // Storage is switched off. The page then opens on the newest dataset.
  }
}
