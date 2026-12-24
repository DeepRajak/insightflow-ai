import { useId } from "react"
import { COL, I_STAMP, LABELS, layout, makeBlocks } from "@/components/three/choreography"
import { PAPER, mix } from "@/components/three/engrave"
import type { Block } from "@/components/three/math"
import { CHECKS, CHECKS_PASSED, RECEIPT_ROWS, RECEIPT_SQL } from "./story-data"

/**
 * One stage of the investigation, 1 to 5, as a flat engraving. Uses the same staging as the 3D scene, so the drawing
 * and the scene can never disagree. It is there before the scene loads, and instead of it on weak devices,
 * under reduced motion, in print and without JavaScript.
 */
const U = 62
const project = (x: number, y: number, z: number): [number, number] => [x * U - z * U * 0.42, -y * U + z * U * 0.34]
const pts = (list: [number, number][]) => list.map((p) => p.map((n) => n.toFixed(1)).join(",")).join(" ")

export function StoryFigure({ step, className }: { step: number; className?: string }) {
  const id = useId().replace(/:/g, "")
  if (step === 5) return <ReceiptFigure className={className} />

  const blocks = layoutFor(step)
  const labels = LABELS.filter((l) => step > l.from && step < l.to)
  const corners = blocks.flatMap((b) => [
    project(b.x, b.y, b.z),
    project(b.x + COL, b.y + b.h, b.z - COL),
  ])
  const xs = corners.map((c) => c[0])
  const ys = corners.map((c) => c[1])
  const pad = labels.length ? 66 : 24
  const bottom = step === 4 ? 230 : 16
  const x0 = Math.min(...xs) - pad
  const y0 = Math.min(...ys) - (labels.length ? 62 : 16)
  let w = Math.max(...xs) + pad - x0 + (step === 1 ? 30 : step === 3 ? 30 : 0)
  const h = Math.max(...ys) + bottom - y0
  let left = x0
  if (step === 4) {
    left -= (420 - w) / 2
    w = 420
  }

  return (
    <svg viewBox={`${left} ${y0} ${w} ${h}`} className={className} aria-hidden="true" focusable="false">
      <defs>
        <pattern id={`flank-${id}`} width="4" height="4" patternUnits="userSpaceOnUse">
          <rect width="4" height="4" fill="#FFFEFB" />
          <rect width="4" height="2.2" fill="#0A0A0A" />
        </pattern>
        <pattern id={`red-${id}`} width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(-45)">
          <rect width="6" height="6" fill="#FFFEFB" />
          <rect width="6" height="3.6" fill="#D2391E" />
        </pattern>
      </defs>
      {blocks.map((b, i) => (
        <BlockShape key={i} b={b} flank={`url(#flank-${id})`} red={`url(#red-${id})`} />
      ))}
      {labels.map((l, i) => {
        const [x, y] = project(...l.at(step))
        return (
          <g key={l.text + l.sub} transform={`translate(${x + (step === 1 ? [20, 118, 54][i] : step === 3 ? [6, 38][i] : 20)} ${y - 8})`} textAnchor="middle">
            {l.sub && (
              <text y={-18} fontSize="13" fill="#3D392F">
                {l.sub}
              </text>
            )}
            <text
              fontSize="17"
              fontWeight="600"
              fill={l.red ? "#A82C18" : "#0A0A0A"}
            >
              {l.text}
            </text>
          </g>
        )
      })}
      {step === 4 &&
        CHECKS.map((c, i) => (
          <g key={c.label} transform={`translate(${left + 12 + (i % 2) * 204} ${Math.max(...ys) + 34 + Math.floor(i / 2) * 96})`}>
            <rect width="192" height="82" fill="none" stroke="#0A0A0A" strokeWidth="4" />
            <rect x="7" y="7" width="178" height="68" fill="none" stroke="#0A0A0A" />
            <text x="96" y="37" textAnchor="middle" fontSize="20" fontWeight="600">{c.stamp[0]}</text>
            <text x="96" y="61" textAnchor="middle" fontSize="20" fontWeight="600">{c.stamp[1]}</text>
          </g>
        ))}
    </svg>
  )
}

function layoutFor(step: number): Block[] {
  const all = makeBlocks()
  layout(step, 1, all)
  return all
    .filter((b, i) => i < I_STAMP && b.h > 0.002 && b.fade < 0.6)
    .sort((a, b) => a.z - b.z || a.x - b.x || a.y - b.y)
}

function BlockShape({ b, flank, red }: { b: Block; flank: string; red: string }) {
  const { x, y, z, h } = b
  const front: [number, number][] = [project(x, y, z), project(x + COL, y, z), project(x + COL, y + h, z), project(x, y + h, z)]
  const side: [number, number][] = [project(x + COL, y, z), project(x + COL, y, z - COL), project(x + COL, y + h, z - COL), project(x + COL, y + h, z)]
  const cap: [number, number][] = [project(x, y + h, z), project(x + COL, y + h, z), project(x + COL, y + h, z - COL), project(x, y + h, z - COL)]
  const line = b.red ? "#D2391E" : mix("#0A0A0A", PAPER, b.fade)
  return (
    <g stroke={line} strokeWidth="1.2" strokeLinejoin="round">
      <polygon points={pts(side)} fill={b.red ? red : b.fade ? "#FFFEFB" : flank} />
      <polygon points={pts(front)} fill={b.red ? red : line} />
      <polygon points={pts(cap)} fill="#FFFEFB" />
    </g>
  )
}

function ReceiptFigure({ className }: { className?: string }) {
  const sql = RECEIPT_SQL.split("\n")
  return (
    <svg viewBox="0 0 380 520" className={className} aria-hidden="true" focusable="false">
      <path d={`M10 14 ${Array.from({ length: 24 }, (_, i) => `l7.5 ${i % 2 ? 6 : -6}l7.5 ${i % 2 ? -6 : 6}`).join("")} V510 H10 Z`} fill="#FFFEFB" stroke="#0A0A0A" />
      <text x="34" y="60" fontSize="26" className="heading-display">InsightFlow</text>
      <rect x="34" y="76" width="312" height="3" />
      <g fontSize="14" className="font-mono">
        <text x="34" y="106">Trail Pack, West</text>
        {RECEIPT_ROWS.map(([a, v, red], i) => (
          <g key={a}>
            <text x="34" y={132 + i * 24}>{a}</text>
            <text x="346" y={132 + i * 24} textAnchor="end" fontWeight="600" fill={red ? "#A82C18" : undefined}>{v}</text>
          </g>
        ))}
        <rect x="34" y="220" width="312" height="1.5" />
        {sql.map((l, i) => (
          <text key={l} x="34" y={248 + i * 21} fontSize="13" xmlSpace="preserve">{l}</text>
        ))}
        <rect x="34" y="434" width="312" height="1.5" />
        <text x="34" y="464">Checks passed</text>
        <text x="346" y="464" textAnchor="end" fontWeight="600">{CHECKS_PASSED}</text>
      </g>
      <rect x="34" y="484" width="312" height="3" />
    </svg>
  )
}
