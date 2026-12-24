import { CanvasTexture, LinearFilter, LinearMipmapLinearFilter } from "three"
import { CHECKS, CHECKS_PASSED, RECEIPT_ROWS, RECEIPT_SQL } from "@/components/landing/story-data"

/** next/font gives families generated names, so read them from the CSS variables. */
function family(variable: string, fallback: string) {
  const name = getComputedStyle(document.documentElement).getPropertyValue(variable).trim()
  return name ? `${name}, ${fallback}` : fallback
}

function canvas(w: number, h: number) {
  const c = document.createElement("canvas")
  c.width = w
  c.height = h
  return { c, g: c.getContext("2d")! }
}

function finish(c: HTMLCanvasElement) {
  const t = new CanvasTexture(c)
  t.generateMipmaps = true
  t.minFilter = LinearMipmapLinearFilter
  t.magFilter = LinearFilter
  t.anisotropy = 8
  return t
}

/** Rubber-stamp impression: ruled box, two lines, and a little missing ink. */
export function stampTexture(i: number) {
  const { c, g } = canvas(512, 324)
  const head = family("--font-gothic", "sans-serif")
  g.strokeStyle = g.fillStyle = "#0A0A0A"
  g.lineWidth = 14
  g.strokeRect(16, 16, 480, 292)
  g.lineWidth = 4
  g.strokeRect(36, 36, 440, 252)
  g.textAlign = "center"
  g.textBaseline = "middle"
  g.font = `600 80px ${head}`
  CHECKS[i].stamp.forEach((line, n) => g.fillText(line, 256, 122 + n * 84, 410))
  g.globalCompositeOperation = "destination-out"
  let seed = 17 + i * 101
  const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647)
  for (let n = 0; n < 420; n++) {
    g.globalAlpha = 0.2 + rnd() * 0.6
    g.beginPath()
    g.arc(rnd() * 512, rnd() * 324, rnd() * 2.6, 0, 7)
    g.fill()
  }
  return finish(c)
}

export function receiptTexture(aspect: number) {
  const W = 1024
  const H = Math.round(W * aspect)
  const { c, g } = canvas(W, H)
  const mono = family("--font-code", "monospace")
  const head = family("--font-gothic", "sans-serif")
  const L = 84
  const R = W - 84
  g.fillStyle = "#FFFEFB"
  g.fillRect(0, 0, W, H)
  g.fillStyle = g.strokeStyle = "#0A0A0A"
  g.textBaseline = "alphabetic"

  g.font = `600 78px ${head}`
  g.fillText("InsightFlow", L, 168)
  g.font = `400 34px ${mono}`
  g.fillText("Finding, with its query", L, 226)

  const rule = (y: number, w = 4) => g.fillRect(L, y, R - L, w)
  const row = (y: number, a: string, b: string, red = false) => {
    g.font = `400 38px ${mono}`
    g.fillStyle = "#0A0A0A"
    g.textAlign = "left"
    g.fillText(a, L, y)
    g.textAlign = "right"
    g.font = `600 38px ${mono}`
    if (red) g.fillStyle = "#D2391E"
    g.fillText(b, R, y)
    g.textAlign = "left"
    g.fillStyle = "#0A0A0A"
  }
  rule(270, 7)
  row(344, "Trail Pack, West", "")
  RECEIPT_ROWS.forEach(([label, value, red], i) => row(408 + i * 64, label, value, red))
  rule(640)

  g.font = `400 36px ${mono}`
  const sql = RECEIPT_SQL.split("\n")
  sql.forEach((line, i) => g.fillText(line, L, 704 + i * 56))
  const y = 704 + sql.length * 56 - 18
  rule(y)
  row(y + 70, "Checks passed", CHECKS_PASSED)
  row(y + 134, "Arithmetic by", "SQL")
  rule(y + 174, 7)
  return finish(c)
}
