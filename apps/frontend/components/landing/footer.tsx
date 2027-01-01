import Link from "next/link"
import { REPO_URL } from "@/lib/site"
import { Byline } from "./byline"

const LINKS = [
  { href: "/#notice", label: "How it works" },
  { href: "/#documents", label: "Check a report" },
  { href: "/accuracy", label: "Accuracy" },
  { href: "/example", label: "Example" },
  { href: "/#faq", label: "Questions" },
  { href: "/login", label: "Sign in" },
  ...(REPO_URL ? [{ href: REPO_URL, label: "Code" }] : []),
]

const FOCUS = "focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ink"

/** The foot of every public page. */
export function FooterSection() {
  return (
    <footer className="border-t border-ink bg-background">
      <div className="container flex flex-col gap-6 pb-6 pt-10 md:flex-row md:items-baseline md:justify-between md:gap-8">
        <Link href="/" className={`heading-display text-3xl ${FOCUS}`}>
          InsightFlow
        </Link>
        <ul className="flex flex-wrap gap-x-7 gap-y-1">
          {LINKS.map((l) => (
            <li key={l.href}>
              <Link href={l.href} className={`inline-block py-2 underline decoration-transparent underline-offset-[6px] hover:decoration-ink ${FOCUS}`}>
                {l.label}
              </Link>
            </li>
          ))}
        </ul>
      </div>
      <div className="container flex flex-wrap items-baseline justify-between gap-x-10 gap-y-2 pb-8 text-sm text-ink-mute">
        <p>MIT licensed. Where a page does not say otherwise, its figures come from a made-up shop.</p>
        <Byline className="[&_a]:inline-block [&_a]:py-1.5 [&_a]:text-ink [&_a]:decoration-ink/40 [&_a:focus-visible]:outline-ink [&_a:hover]:decoration-ink" />
      </div>
    </footer>
  )
}
