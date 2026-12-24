"use client"

const button = { font: "inherit", fontWeight: 500, minHeight: 48, padding: "0 24px", border: "1px solid #0A0A0A", cursor: "pointer" }

/** Shown when the frame around every page fails, so it brings its own styles and needs nothing else. */
export default function GlobalError({ reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <html lang="en">
      <body style={{ margin: 0, background: "#F8F6F2", color: "#0A0A0A", font: "18px/1.55 system-ui, sans-serif" }}>
        <title>This page broke | InsightFlow</title>
        <main style={{ maxWidth: 640, margin: "0 auto", padding: "20vh 24px" }}>
          <h1 style={{ margin: 0, fontSize: "clamp(2.5rem, 8vw, 4rem)", lineHeight: 1 }}>This page broke.</h1>
          <p style={{ margin: "24px 0 36px" }}>
            Your data is safe. Try again, and if it keeps breaking, come back in a few minutes.
          </p>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 12 }}>
            <button type="button" onClick={reset} style={{ ...button, background: "#0A0A0A", color: "#FAF7F2" }}>Try again</button>
            {/* A full page load on purpose: it starts everything from nothing. */}
            <button type="button" onClick={() => window.location.assign("/")} style={{ ...button, background: "transparent", color: "#0A0A0A" }}>
              Go to the home page
            </button>
          </div>
        </main>
      </body>
    </html>
  )
}
