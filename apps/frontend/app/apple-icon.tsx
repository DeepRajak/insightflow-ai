import { ImageResponse } from "next/og"

export const size = { width: 180, height: 180 }
export const contentType = "image/png"

const BARS = [
  { left: 22, top: 40, height: 118, color: "#0A0A0A" },
  { left: 73, top: 23, height: 135, color: "#0A0A0A" },
  { left: 124, top: 62, height: 28, color: "#D2391E" },
  { left: 124, top: 101, height: 57, color: "#0A0A0A" },
]

/** app/icon.svg for home screens, which want a PNG. */
export default function AppleIcon() {
  return new ImageResponse(
    (
      <div style={{ display: "flex", width: "100%", height: "100%", background: "#FAF7F2" }}>
        {BARS.map((b) => (
          <div key={`${b.left}-${b.top}`} style={{ position: "absolute", left: b.left, top: b.top, width: 34, height: b.height, background: b.color }} />
        ))}
      </div>
    ),
    size,
  )
}
