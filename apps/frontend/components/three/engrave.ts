import type { Block } from "./math"

/**
 * Draws blocks as SVG through the same camera as the 3D scene, so the drawing and the scene are the
 * same picture and one can take over from the other without a jump. No three.js in here.
 * It is what weak devices, data savers and first paint get.
 */
export type Point = [x: number, y: number, z: number]

export interface View {
  pos: Point
  look: Point
  /** Vertical field of view in degrees. */
  fov: number
}

/** The canvas is this many units high, whatever its size on screen. (0, 0) is where the camera looks. */
const HIGH = 1000

/** The page, as the browser shows it. */
export const PAPER = "#F8F6F2"
const CARD = "#FFFEFB"
const INK = "#0A0A0A"
const RED = "#D2391E"
/** Where the light throws a point that is one unit up. The scene's shadow shader uses the same. */
const LIGHT = { x: 0.42, z: -0.2 }

const channels = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16))
export function mix(from: string, to: string, t: number) {
  const b = channels(to)
  return `#${channels(from).map((v, i) => Math.round(v + (b[i] - v) * t).toString(16).padStart(2, "0")).join("")}`
}
const smooth = (a: number, b: number, v: number) => {
  const t = Math.min(1, Math.max(0, (v - a) / (b - a)))
  return t * t * (3 - 2 * t)
}
const n = (v: number) => String(Math.round(v * 10) / 10)
const path = (points: Point[]) => `M${points.map((p) => `${n(p[0])} ${n(p[1])}`).join("L")}Z`

/** World point to picture point. The third number is the distance from the camera. */
export function lens({ pos, look, fov }: View) {
  const reach = Math.hypot(look[0] - pos[0], look[1] - pos[1], look[2] - pos[2])
  const [fx, fy, fz] = [0, 1, 2].map((k) => (look[k] - pos[k]) / reach)
  const flat = Math.hypot(fx, fz)
  const [rx, rz] = [-fz / flat, fx / flat]
  // Up is right cross forward.
  const [ux, uy, uz] = [-rz * fy, rz * fx - rx * fz, rx * fy]
  const zoom = HIGH / 2 / Math.tan((fov * Math.PI) / 360)
  return (x: number, y: number, z: number): Point => {
    const [dx, dy, dz] = [x - pos[0], y - pos[1], z - pos[2]]
    const depth = dx * fx + dy * fy + dz * fz
    return [((dx * rx + dz * rz) * zoom) / depth, (-(dx * ux + dy * uy + dz * uz) * zoom) / depth, depth]
  }
}

interface EngraveOptions {
  /** Keeps pattern names apart when several drawings share a page. */
  id: string
  /** Distances at which the haze starts and ends. */
  haze: [number, number]
  /** Rules printed on the page: every so many units, fading out around a point. */
  rules?: { from: number; every: number; around: [number, number] }
  /** Columns grow out of the page once, in CSS. */
  rise?: boolean
}

export function engrave(blocks: Block[], view: View, { id, haze, rules, rise }: EngraveOptions): string {
  const at = lens(view)
  const hazeAt = (depth: number) => smooth(haze[0], haze[1], depth) * 0.94
  const patterns: string[] = []

  /** Ruled lines running along `along`, `per` of them to one unit of `across`. */
  const hatch = (name: string, spot: Point, along: Point, across: Point, per: number, duty: number, pen: string, ground?: string) => {
    const a = at(...spot)
    const b = at(spot[0] + along[0], spot[1] + along[1], spot[2] + along[2])
    const c = at(spot[0] + across[0] / per, spot[1] + across[1] / per, spot[2] + across[2] / per)
    const angle = Math.atan2(b[1] - a[1], b[0] - a[0])
    const gap = Math.abs((c[1] - a[1]) * Math.cos(angle) - (c[0] - a[0]) * Math.sin(angle))
    const key = `${id}-${name}`
    patterns.push(
      `<pattern id="${key}" width="9" height="${gap.toFixed(3)}" patternUnits="userSpaceOnUse" patternTransform="translate(${n(a[0])} ${n(a[1])}) rotate(${((angle * 180) / Math.PI).toFixed(2)})">` +
        (ground ? `<rect width="9" height="${gap.toFixed(3)}" fill="${ground}"/>` : "") +
        `<rect width="9" height="${(gap * duty).toFixed(3)}" fill="${pen}"/></pattern>`,
    )
    return `url(#${key})`
  }

  const shown = blocks.filter((b) => b.h > 0.002 && b.fade < 0.99)
  const rows = [...new Set(shown.map((b) => b.z))].sort((a, b) => a - b)
  let out = ""
  let shadows = ""
  let turn = 0

  rows.forEach((z, r) => {
    const row = shown.filter((b) => b.z === z).sort((a, b) => Math.abs(b.x - view.pos[0]) - Math.abs(a.x - view.pos[0]) || a.y - b.y)
    const middle = row[Math.floor(row.length / 2)]
    const mist = hazeAt(at(middle.x, 1, z)[2])

    // ---- shadows: every block pressed flat along the light, joined into one shape ----
    const cast = row.map((b) => {
      const spots: Point[] = []
      for (const y of [b.y, b.y + b.h])
        for (const [x, d] of [[0, 0], [b.w, 0], [b.w, -b.d], [0, -b.d]]) spots.push(at(b.x + x + y * LIGHT.x, 0, b.z + d + y * LIGHT.z))
      return path(hull(spots))
    })
    const lines = hatch(`s${r}`, [middle.x, 0, z], [1, 0, 0], [0, 0, 1], 11, 0.3, INK)
    shadows += `<g opacity="${n(1 - mist)}"><path d="${cast.join("")}" fill-opacity=".07"/><path d="${cast.join("")}" fill="${lines}" fill-opacity=".32"/></g>`

    // ---- blocks ----
    let column = ""
    row.forEach((b, i) => {
      const k = 1 - (1 - b.fade) * (1 - hazeAt(at(b.x, b.y + b.h / 2, z)[2]))
      const pen = mix(b.red ? RED : INK, PAPER, k)
      const card = mix(CARD, PAPER, k)
      // Shared by the row, except where a block is red or faded on its own.
      const kind = b.red ? `r${r}` : b.fade ? `f${r}-${i}` : `k${r}`
      const known = patterns.some((p) => p.startsWith(`<pattern id="${id}-${kind}"`))
      const flank = known
        ? `url(#${id}-${kind})`
        : hatch(kind, [b.x + b.w, 1, z], [0, 0.35, 1], [0, 1, 0], 13, b.red ? 0.3 : 0.56, pen, card)
      const front = b.red
        ? patterns.some((p) => p.startsWith(`<pattern id="${id}-d${r}"`)) ? `url(#${id}-d${r})` : hatch(`d${r}`, [b.x, b.y, z], [1, -1, 0], [0, 1, 0], 9, 0.62, pen, card)
        : pen
      const face = (list: Point[], fill: string) => `<path d="${path(list)}" fill="${fill}"/>`
      const [x0, x1, y0, y1, z1] = [b.x, b.x + b.w, b.y, b.y + b.h, z - b.d]
      let drawn = ""
      if (view.pos[0] > x1) drawn += face([at(x1, y0, z), at(x1, y0, z1), at(x1, y1, z1), at(x1, y1, z)], flank)
      if (view.pos[0] < x0) drawn += face([at(x0, y0, z), at(x0, y0, z1), at(x0, y1, z1), at(x0, y1, z)], flank)
      drawn += face([at(x0, y0, z), at(x1, y0, z), at(x1, y1, z), at(x0, y1, z)], front)
      if (view.pos[1] > y1) drawn += face([at(x0, y1, z), at(x1, y1, z), at(x1, y1, z1), at(x0, y1, z1)], card)
      column += `<g stroke="${pen}"${rise && b.red ? ' class="late"' : ""}>${drawn}</g>`
      if (row[i + 1]?.x === b.x) return
      out += rise ? `<g class="rise" style="animation-delay:${turn * 22}ms">${column}</g>` : column
      column = ""
      turn += 1
    })
  })

  return (
    `<defs>${patterns.join("")}</defs>` + (rules ? ruled(at, rules, id) : "") + `<g fill="${INK}"${rise ? ' class="cast"' : ""}>${shadows}</g>` +
    `<g stroke-width="1.3" stroke-linejoin="round">${out}</g>`
  )
}

/** Ledger lines across the page. They fade out well before they end. */
function ruled(at: ReturnType<typeof lens>, { from, every, around: [cx, cz] }: NonNullable<EngraveOptions["rules"]>, id: string) {
  let out = ""
  for (let k = -9; k <= 9; k++) {
    const z = from + k * every
    const reach = 19 ** 2 - ((z - cz) * 1.35) ** 2
    if (reach <= 0) continue
    const half = Math.sqrt(reach) / 0.85
    const a = at(cx - half, 0, z)
    const b = at(cx + half, 0, z)
    const stops = Array.from({ length: 9 }, (_, i) => {
      const x = cx - half + (i / 8) * 2 * half
      const p = at(x, 0, z)
      const ink = 0.2 * (1 - smooth(7, 19, Math.hypot((x - cx) * 0.85, (z - cz) * 1.35)))
      return `<stop offset="${((p[0] - a[0]) / (b[0] - a[0])).toFixed(3)}" stop-opacity="${ink.toFixed(3)}"/>`
    })
    const ends = `x1="${n(a[0])}" y1="${n(a[1])}" x2="${n(b[0])}" y2="${n(b[1])}"`
    out += `<linearGradient id="${id}-g${k}" gradientUnits="userSpaceOnUse" ${ends}>${stops.join("")}</linearGradient><line ${ends} stroke="url(#${id}-g${k})"/>`
  }
  return `<g stroke-width="1.3">${out}</g>`
}

/** Outline around a set of points, always in the same direction so joined shapes do not cancel out. */
function hull(points: Point[]): Point[] {
  const sorted = [...points].sort((a, b) => a[0] - b[0] || a[1] - b[1])
  const half = (list: Point[]) => {
    const line: Point[] = []
    for (const p of list) {
      while (line.length > 1) {
        const [a, b] = line.slice(-2)
        if ((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]) > 0) break
        line.pop()
      }
      line.push(p)
    }
    return line.slice(0, -1)
  }
  return [...half(sorted), ...half(sorted.reverse())]
}
