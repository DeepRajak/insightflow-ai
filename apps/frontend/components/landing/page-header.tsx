import Link from "next/link"
import { REPO_URL } from "@/lib/site"
import { cn } from "@/lib/utils"
import { ActionLink } from "./action-link"
import { Author } from "./byline"

const FOCUS =
  "focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ink"
const LINK = `inline-flex min-h-10 items-center underline decoration-2 underline-offset-8 hover:decoration-ink ${FOCUS}`

/** The head of the public pages other than the landing page. `here` is the page being shown. */
export function PageHeader({ here }: { here?: "/example" | "/accuracy" }) {
  return (
    <header className="sticky top-0 z-30 border-b border-ink/20 bg-background print:hidden">
      <div className="container flex h-16 items-center justify-between gap-4">
        <div className="flex items-baseline gap-3">
          <Link href="/" className={`heading-display inline-flex min-h-10 items-center text-2xl ${FOCUS}`}>InsightFlow</Link>
          <Author className="hidden lg:inline" />
        </div>
        <div className="flex items-center gap-4 text-[0.9375rem] sm:gap-7">
          <nav aria-label="Main" className="flex gap-4 sm:gap-7">
            {([["/accuracy", "Accuracy"], ["/example", "Example"]] as const).map(([href, label]) => (
              <Link
                key={href}
                href={href}
                aria-current={here === href ? "page" : undefined}
                // On a phone only the way to the other page is needed here.
                className={cn(LINK, here === href ? "decoration-ink max-sm:hidden" : "decoration-transparent")}
              >
                {label}
              </Link>
            ))}
            {REPO_URL && <a href={REPO_URL} className={`${LINK} decoration-transparent max-md:hidden`}>Code</a>}
          </nav>
          <Link href="/login" className={`${LINK} decoration-transparent`}>Sign in</Link>
          <ActionLink href="/register" className="hidden min-h-10 px-4 py-1.5 text-[0.9375rem] sm:inline-flex">Create account</ActionLink>
        </div>
      </div>
    </header>
  )
}
