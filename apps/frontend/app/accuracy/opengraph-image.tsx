import { bigChanges } from "@/components/accuracy/summary"
import { PREVIEW, previewImage } from "@/components/landing/preview-image"
import results from "@/lib/accuracy.json"

const big = bigChanges()
const { quiet } = results.engine

export const size = PREVIEW
export const contentType = "image/png"
export const alt = `${big.tried} large changes were hidden in made-up shops. InsightFlow named ${big.found} of them exactly, and raised a false alarm in ${quiet.false_alarm} of ${quiet.tried} shops where nothing was hidden.`

/** The score, one square per hidden change, misses in red. */
export default function Image() {
  const cell = Math.floor(1088 / Math.ceil(big.tried / 7)) - 4
  return previewImage(
    <div style={{ display: "flex", flexDirection: "column", width: "100%" }}>
      <div style={{ fontFamily: "Heading", fontSize: 36 }}>InsightFlow</div>
      <div style={{ display: "flex", flexDirection: "column", marginTop: 24, fontFamily: "Heading", fontSize: 88, lineHeight: 0.98, letterSpacing: "-0.01em" }}>
        <span>{`${big.tried} large changes, hidden.`}</span>
        <span>{`${big.found} of them named.`}</span>
      </div>
      <div style={{ marginTop: 24, fontSize: 30, lineHeight: 1.35 }}>
        {`The misses are published too. So are the ${quiet.false_alarm} false alarms in ${quiet.tried} quiet shops.`}
      </div>
      <div style={{ display: "flex", flexWrap: "wrap", marginTop: "auto" }}>
        {Array.from({ length: big.tried }, (_, i) => (
          <div key={i} style={{ width: cell, height: cell, margin: 2, background: i < big.found ? "#0A0A0A" : "#D2391E" }} />
        ))}
      </div>
    </div>,
  )
}
