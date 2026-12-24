import Link from "next/link"
import { EvidenceCard } from "./evidence-card"
import { FACTS, SOURCES } from "./example-facts"

/** What the program does and what the AI does. Each of these is how the engine works today. */
const RULES = [
  ["Fixed code finds the change", "It asks the same questions of the data every time, so the same file gives the same finding."],
  ["The AI adds two sentences at most", "They are marked. When you type a question of your own, the AI writes the query and the database runs it."],
  ["Figures are looked up", "Each figure is looked up in the query result before you read it."],
]

export function EvidenceSection() {
  return (
    <section id="evidence" tabIndex={-1} className="relative scroll-mt-16 overflow-x-clip border-t border-ink bg-paper-soft py-16 focus:outline-none md:py-24">
      <div className="container">
        <h2 className="heading-display text-[clamp(2.25rem,4.6vw,4.25rem)]">Press any figure to see where it came from.</h2>

        <EvidenceCard facts={FACTS} sources={SOURCES} />

        <ul className="mt-12 grid gap-8 md:mt-16 md:grid-cols-3 md:gap-12">
          {RULES.map(([title, text]) => (
            <li key={title} className="border-t-2 border-ink pt-4">
              <h3 className="text-lg font-semibold md:text-xl">{title}</h3>
              <p className="mt-1.5 leading-relaxed">{text}</p>
            </li>
          ))}
        </ul>
        <p className="mt-6 md:mt-8">
          <Link
            href="/example"
            className="inline-block py-2 text-lg font-medium underline decoration-ink/40 underline-offset-[6px] hover:decoration-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ink"
          >
            Read the whole write-up, with its queries
          </Link>
        </p>
      </div>
    </section>
  )
}
