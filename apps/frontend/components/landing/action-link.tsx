import Link from "next/link"
import { cn } from "@/lib/utils"

const TONES = {
  ink: "border-ink bg-ink text-paper hover:bg-ink/85",
  outline: "border-ink bg-background text-ink hover:bg-ink hover:text-paper",
  paper: "border-paper bg-paper text-ink hover:bg-paper/85 focus-visible:outline-paper",
}

/** The look of `ActionLink`, for a real button. */
export const actionLink = (tone: keyof typeof TONES = "ink", className?: string) =>
  cn(
    "inline-flex min-h-12 items-center justify-center border px-6 py-3 text-base font-medium transition-colors duration-150",
    "focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ink",
    TONES[tone],
    className,
  )

/** The public pages' one button. "outline" is the second choice beside it, "paper" is for ink and red backgrounds. */
export function ActionLink({
  href,
  children,
  tone = "ink",
  className,
}: {
  href: string
  children: React.ReactNode
  tone?: keyof typeof TONES
  className?: string
}) {
  return (
    <Link href={href} className={actionLink(tone, className)}>
      {children}
    </Link>
  )
}
