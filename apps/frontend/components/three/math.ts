/** Shared by the scenes and their drawings. No three.js in here. */
export const clamp01 = (n: number) => Math.min(1, Math.max(0, n))
export const lerp = (a: number, b: number, t: number) => a + (b - a) * t
export const ease = (t: number) => {
  const c = clamp01(t)
  return c * c * c * (c * (c * 6 - 15) + 10)
}
/** Eased progress of `s` through the window [a, b]. */
export const span = (s: number, a: number, b: number) => ease((s - a) / (b - a))

export interface Block {
  x: number
  y: number
  z: number
  w: number
  h: number
  d: number
  /** 0 = ink, 1 = vermillion (what went missing, or changed) */
  red: number
  /** 0 = full strength, 1 = paper */
  fade: number
  /** 0 = no line where this block meets the one below it, 1 = cut line */
  cut: number
}

/** A number that others can follow, for values that change on every frame. */
export interface Dial {
  get(): number
  set(value: number): void
  /** Returns the function that stops listening. */
  on(listener: () => void): () => void
}

export function makeDial(value = 0): Dial {
  const listeners = new Set<() => void>()
  return {
    get: () => value,
    set(next) {
      if (next === value) return
      value = next
      listeners.forEach((l) => l())
    },
    on(listener) {
      listeners.add(listener)
      return () => void listeners.delete(listener)
    },
  }
}
