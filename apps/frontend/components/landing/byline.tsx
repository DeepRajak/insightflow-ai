import type { ReactNode } from "react"
import { AUTHOR, AUTHOR_URL } from "@/lib/site"
import { cn } from "@/lib/utils"

const LINKS =
  "[&_a]:font-medium [&_a]:underline [&_a]:underline-offset-4 [&_a:focus-visible]:outline [&_a:focus-visible]:outline-2 [&_a:focus-visible]:outline-offset-4"

/** Who made this, from the environment (lib/site.ts), and whatever comes after it. Nothing when neither is known. */
export function Byline({ children, className }: { children?: ReactNode; className?: string }) {
  if (!AUTHOR && !children) return null
  return (
    <p className={cn(LINKS, className)}>
      {AUTHOR && <>Designed and built by {AUTHOR_URL ? <a href={AUTHOR_URL}>{AUTHOR}</a> : AUTHOR}. </>}
      {children}
    </p>
  )
}

/** Set beside the name like a byline, on every public page's top bar. Nothing until the author is known. */
export function Author({ className }: { className?: string }) {
  if (!AUTHOR) return null
  return (
    <span className={cn("whitespace-nowrap text-sm text-ink-mute", className)}>
      by {AUTHOR_URL ? <a href={AUTHOR_URL} className="underline decoration-ink/30 underline-offset-4 hover:decoration-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ink">{AUTHOR}</a> : AUTHOR}
    </span>
  )
}
