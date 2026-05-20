/**
 * Masthead — appears between hero and capabilities. A "rule and credit"
 * editorial divider with running-text dateline.
 */
export function Masthead() {
  return (
    <section className="border-y border-foreground/20 bg-background">
      <div className="container flex flex-wrap items-baseline justify-between gap-4 py-3 font-mono text-[10px] uppercase tracking-[0.2em] text-muted-foreground">
        <span>The InsightFlow Quarterly</span>
        <span className="tabular">
          {new Date().toLocaleDateString("en-US", {
            weekday: "long",
            month: "long",
            day: "numeric",
            year: "numeric",
          })}
        </span>
        <span>Established 2026 · Free to read</span>
      </div>
    </section>
  )
}
