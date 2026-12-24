import { PREVIEW, previewImage } from "@/components/landing/preview-image"
import { AFTER, BEFORE, CHECKS_PASSED, RECEIPT_ROWS, WEEKS, number } from "@/components/landing/story-data"

export const size = PREVIEW
export const contentType = "image/png"
export const alt =
  "Revenue fell 12.6% in a week. Trail Pack in West fell by more than the total. Beside it, a receipt with the figures, the query and the checks that passed."

const SQL = ["SELECT week, SUM(revenue)", "FROM data", "WHERE region = 'West'", "  AND product = 'Trail Pack'", "GROUP BY week"]

/** A finding and its receipt, from the sample shop. */
export default function Image() {
  const last = WEEKS.slice(-9)
  const bar = (v: number) => Math.round((v / 31000) * 150)
  return previewImage(
    <>
      <div style={{ display: "flex", flexDirection: "column", width: 640 }}>
        <div style={{ fontFamily: "Heading", fontSize: 36 }}>InsightFlow</div>
        <div style={{ marginTop: 26, fontFamily: "Heading", fontSize: 92, lineHeight: 0.96, letterSpacing: "-0.01em" }}>
          Revenue fell 12.6% in a week.
        </div>
        <div style={{ marginTop: 24, fontSize: 30, lineHeight: 1.35 }}>
          Trail Pack in West fell by more than the total.
        </div>
        <div style={{ display: "flex", alignItems: "flex-end", marginTop: "auto", width: 560, borderBottom: "3px solid #0A0A0A" }}>
          {last.map((v, i) => (
            <div key={i} style={{ display: "flex", flexDirection: "column", width: 46, marginRight: 16 }}>
              {i === last.length - 1 && <div style={{ height: bar(BEFORE) - bar(AFTER), background: "#D2391E" }} />}
              <div style={{ height: bar(v), background: "#0A0A0A" }} />
            </div>
          ))}
        </div>
      </div>
      <div style={{ display: "flex", flexDirection: "column", marginLeft: "auto", width: 424, height: 510, padding: "28px 32px", background: "#FFFEFB", border: "2px solid #0A0A0A", boxShadow: "12px 12px 0 #0A0A0A" }}>
        <div style={{ paddingBottom: 14, borderBottom: "4px solid #0A0A0A", fontFamily: "Heading", fontSize: 32 }}>Trail Pack, West</div>
        <div style={{ display: "flex", flexDirection: "column", padding: "12px 0 14px", borderBottom: "2px solid #0A0A0A" }}>
          {RECEIPT_ROWS.map(([label, value, red]) => (
            <div key={label} style={{ display: "flex", justifyContent: "space-between", marginTop: 6, fontSize: 24 }}>
              <span>{label}</span>
              <span style={{ fontFamily: "Heading", color: red ? "#A82C18" : "#0A0A0A" }}>{value}</span>
            </div>
          ))}
        </div>
        <div style={{ display: "flex", flexDirection: "column", padding: "16px 0", fontFamily: "Mono", fontSize: 20, lineHeight: 1.5, whiteSpace: "pre" }}>
          {SQL.map((line) => <div key={line}>{line}</div>)}
        </div>
        <div style={{ display: "flex", justifyContent: "space-between", marginTop: "auto", paddingTop: 14, borderTop: "2px solid #0A0A0A", fontSize: 24 }}>
          <span>Checks passed</span>
          <span style={{ fontFamily: "Heading" }}>{CHECKS_PASSED}</span>
        </div>
      </div>
    </>,
  )
}
