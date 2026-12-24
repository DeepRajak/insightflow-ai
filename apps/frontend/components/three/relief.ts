import type { Block } from "./math"
import type { View } from "./engrave"

/** A series as a row of columns: where they stand and where the camera is. No three.js in here. */
const TALLEST = 3
const STEP = 0.78
const WIDTH = 0.52
const HALF = Math.tan((22 * Math.PI) / 360)
/** Where the drawing is taken from, and where the scene opens. Runs 0 to 1 as the page scrolls past. */
export const START = 0.4

/** Oldest first. The last one is the period in the story. Null leaves a gap. */
export type Values = Array<number | null>

export function reliefBlocks(values: Values): Block[] {
  const top = Math.max(...values.map((v) => v ?? 0), 1e-9)
  const last = values.length - 1
  const now = values[last]
  const before = values[last - 1]
  const column = (i: number, from: number, to: number, red = 0): Block => ({
    x: (i - last / 2) * STEP - WIDTH / 2, y: (from / top) * TALLEST, z: WIDTH / 2,
    w: WIDTH, h: ((to - from) / top) * TALLEST, d: WIDTH, red, fade: 0, cut: 1,
  })
  const row = values.slice(0, last).map((v, i) => column(i, 0, v ?? 0))
  if (now == null || before == null) return [...row, column(last, 0, now ?? 0)]
  // Red is the difference to the period before, whichever way it went.
  return [...row, column(last, 0, Math.min(now, before)), column(last, Math.min(now, before), Math.max(now, before), 1)]
}

/** Scrolling walks around the row: from the side at first, to nearly above it. */
export function reliefView(count: number, aspect: number, s = START): View & { haze: [number, number] } {
  const long = count * STEP
  // Far enough back that the whole row fits, on a narrow screen as well.
  const far = Math.max((long * 0.5) / (HALF * aspect), (TALLEST * 0.767) / HALF) + 1.5
  const angle = 0.55 + (s - 0.5) * 1.1
  return {
    pos: [Math.sin(angle) * far, far * (0.24 + s * 0.42), Math.cos(angle) * far],
    look: [0, 1.2, 0],
    fov: 22,
    haze: [far + long * 0.25, far + long * 0.95],
  }
}

/** Width of the drawing for a row this long, when it is 1,000 high. */
export const reliefWidth = (count: number) => Math.round((500 / (TALLEST * 0.767)) * count * STEP)
