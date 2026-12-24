import Link from "next/link"
import type { ReactNode } from "react"

/** A page with one thing to say: nothing was found, or something broke. The receipt is blank on purpose. */
export function Plain({ title, text, children }: { title: string; text: string; children: ReactNode }) {
  return (
    <div className="flex min-h-screen flex-col bg-background">
      <header className="container flex h-16 items-center">
        <Link href="/" className="heading-display inline-flex min-h-10 items-center text-2xl focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ink">
          InsightFlow
        </Link>
      </header>
      <main className="container grid flex-1 items-center gap-12 py-12 md:grid-cols-12">
        <div className="md:col-span-7">
          <h1 className="heading-display text-[clamp(2.75rem,7vw,5.5rem)]">{title}</h1>
          <p className="mt-6 max-w-[30rem] text-lg leading-relaxed">{text}</p>
          <div className="mt-9 flex flex-wrap gap-3">{children}</div>
        </div>
        <div aria-hidden="true" className="hidden justify-self-center border border-ink bg-paper-card p-7 shadow-[8px_8px_0_#0A0A0A] md:col-span-5 md:block md:w-72 md:rotate-2">
          <p className="heading-display text-3xl">InsightFlow</p>
          <div className="mt-4 border-t-[3px] border-ink" />
          {["What changed", "Checks passed", "Query"].map((line) => (
            <p key={line} className="flex items-end gap-3 pt-5">
              {line}
              <span className="mb-1.5 flex-1 border-b border-dashed border-ink/50" />
            </p>
          ))}
          <div className="mt-7 border-t border-ink" />
          <p className="tabular mt-4 flex justify-between"><span>Rows returned</span><span>0</span></p>
        </div>
      </main>
    </div>
  )
}
