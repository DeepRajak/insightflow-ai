"use client"

import Link from "next/link"
import { useEffect, useLayoutEffect, useRef, useState, type ComponentPropsWithoutRef } from "react"
import { Menu, X } from "lucide-react"
import { useScrollProgress } from "@/components/motion"
import { REPO_URL } from "@/lib/site"
import { cn } from "@/lib/utils"
import { ActionLink } from "./action-link"
import { Author, Byline } from "./byline"

const NAV = [
  { href: "#notice", label: "How it works" },
  { href: "#documents", label: "Check a report" },
  { href: "/accuracy", label: "Accuracy" },
  { href: "/example", label: "Example" },
  { href: "#faq", label: "Questions" },
  ...(REPO_URL ? [{ href: REPO_URL, label: "Code" }] : []),
]

const FOCUS =
  "focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ink"

/** Anchors for places on this page and for other sites, so the smooth scroller sees them. */
function NavLink(props: ComponentPropsWithoutRef<"a"> & { href: string }) {
  return props.href.startsWith("/") ? <Link {...props} /> : <a {...props} />
}

export function Navbar() {
  const [scrolled, setScrolled] = useState(false)
  const [open, setOpen] = useState(false)
  const [here, setHere] = useState<string | null>(null)
  const toggle = useRef<HTMLButtonElement>(null)
  const page = useRef<HTMLElement>(null)
  const line = useRef<HTMLDivElement>(null)

  useLayoutEffect(() => {
    page.current = document.documentElement
  }, [])
  useScrollProgress(page, (p) => {
    if (line.current) line.current.style.transform = `scaleX(${p.toFixed(4)})`
  }, { start: [0, 0], end: [1, 1], smooth: false })

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 16)
    onScroll()
    window.addEventListener("scroll", onScroll, { passive: true })
    // Marks the menu entry of whichever section crosses the middle of the screen.
    const crossing = new Set<HTMLElement>()
    const middle = new IntersectionObserver((entries) => {
      for (const e of entries) crossing[e.isIntersecting ? "add" : "delete"](e.target as HTMLElement)
      setHere([...crossing].at(-1)?.dataset.nav ?? null)
    }, { rootMargin: "-50% 0px" })
    document.querySelectorAll("main > section").forEach((s) => middle.observe(s))
    return () => {
      window.removeEventListener("scroll", onScroll)
      middle.disconnect()
    }
  }, [])

  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return
      setOpen(false)
      toggle.current?.focus()
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [open])

  return (
    <header
      className={cn(
        "fixed inset-x-0 top-0 z-50 border-b transition-colors duration-200 print:hidden",
        scrolled || open ? "border-ink/20 bg-background" : "border-transparent",
      )}
    >
      <div className="container flex h-16 items-center justify-between gap-6">
        <div className="flex items-baseline gap-3">
          <Link href="/" className={cn("heading-display inline-flex min-h-10 items-center text-2xl", FOCUS)}>
            InsightFlow
          </Link>
          <Author className="hidden xl:inline" />
        </div>

        <nav aria-label="Main" className="hidden items-center gap-7 lg:flex">
          {NAV.map((l) => (
            <NavLink
              key={l.href}
              href={l.href}
              aria-current={here === l.href ? "true" : undefined}
              className={cn(
                "py-2.5 text-[0.9375rem] underline decoration-2 underline-offset-8 transition-colors hover:text-ink-mute",
                here === l.href ? "decoration-ink" : "decoration-transparent",
                FOCUS,
              )}
            >
              {l.label}
            </NavLink>
          ))}
        </nav>

        <div className="hidden items-center gap-6 lg:flex">
          <Link href="/login" className={cn("py-2.5 text-[0.9375rem] hover:text-ink-mute", FOCUS)}>
            Sign in
          </Link>
          <ActionLink href="/register" className="min-h-10 px-4 py-1.5 text-[0.9375rem]">
            Create account
          </ActionLink>
        </div>

        <button
          ref={toggle}
          type="button"
          className={cn("-mr-3 grid h-12 w-12 place-items-center lg:hidden", FOCUS)}
          onClick={() => setOpen((v) => !v)}
          aria-expanded={open}
          aria-controls="mobile-menu"
          aria-label={open ? "Close menu" : "Open menu"}
        >
          {open ? <X className="h-6 w-6" /> : <Menu className="h-6 w-6" />}
        </button>
      </div>

      <div ref={line} aria-hidden className="absolute inset-x-0 -bottom-px h-0.5 origin-left scale-x-0 bg-ink" />

      <div id="mobile-menu" hidden={!open} className="h-[calc(100dvh-4rem)] overflow-y-auto border-t border-ink/20 bg-background lg:hidden" data-lenis-prevent>
        <nav aria-label="Main, mobile" className="container flex flex-col py-4">
          {NAV.map((l) => (
            <NavLink
              key={l.href}
              href={l.href}
              onClick={() => setOpen(false)}
              className={cn("heading-display border-b border-ink/20 py-3.5 text-2xl", FOCUS)}
            >
              {l.label}
            </NavLink>
          ))}
          <div className="mt-6 grid grid-cols-2 gap-3">
            <Link href="/login" className={cn("grid min-h-12 place-items-center border border-ink text-base font-medium", FOCUS)}>
              Sign in
            </Link>
            <ActionLink href="/register" className="whitespace-nowrap px-3">Create account</ActionLink>
          </div>
          <Byline className="mt-6 text-ink-mute [&_a]:text-ink [&_a]:decoration-ink/40 [&_a:focus-visible]:outline-ink" />
        </nav>
      </div>
    </header>
  )
}
