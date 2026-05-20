"use client"

import Link from "next/link"
import { useEffect, useState } from "react"
import { motion } from "framer-motion"
import { Menu, X } from "lucide-react"
import { cn } from "@/lib/utils"

const NAV = [
  { href: "#analysis", label: "Analysis" },
  { href: "#method", label: "Method" },
  { href: "#voices", label: "Voices" },
  { href: "#subscriptions", label: "Subscriptions" },
  { href: "#faq", label: "Index" },
]

export function Navbar() {
  const [scrolled, setScrolled] = useState(false)
  const [open, setOpen] = useState(false)

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 16)
    onScroll()
    window.addEventListener("scroll", onScroll, { passive: true })
    return () => window.removeEventListener("scroll", onScroll)
  }, [])

  return (
    <motion.header
      initial={{ y: -20, opacity: 0 }}
      animate={{ y: 0, opacity: 1 }}
      transition={{ duration: 0.4, ease: "easeOut" }}
      className={cn(
        "fixed inset-x-0 top-0 z-50 transition-all",
        scrolled
          ? "border-b border-ink/15 bg-background/85 backdrop-blur-md"
          : "bg-transparent",
      )}
    >
      <div className="container flex h-16 items-center justify-between gap-8">
        <Link href="/" className="group flex items-baseline gap-2">
          <span className="font-serif text-2xl font-medium tracking-tightest text-foreground">
            Insight<span className="italic text-vermillion">Flow</span>
          </span>
          <span className="hidden font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground sm:inline">
            · Vol. I
          </span>
        </Link>

        <nav className="hidden items-center gap-7 md:flex">
          {NAV.map((l) => (
            <Link
              key={l.href}
              href={l.href}
              className="font-mono text-[11px] uppercase tracking-[0.18em] text-foreground/70 transition-colors hover:text-vermillion"
            >
              {l.label}
            </Link>
          ))}
        </nav>

        <div className="hidden items-center gap-3 md:flex">
          <Link
            href="/login"
            className="font-mono text-[11px] uppercase tracking-[0.18em] text-foreground/70 hover:text-foreground"
          >
            Log in
          </Link>
          <Link
            href="/register"
            className="group inline-flex items-center gap-1.5 border border-foreground bg-foreground px-4 py-2 font-mono text-[11px] uppercase tracking-[0.18em] text-background transition-colors hover:bg-vermillion hover:border-vermillion"
          >
            Subscribe
            <span className="transition-transform group-hover:translate-x-0.5">→</span>
          </Link>
        </div>

        <button
          className="rounded-sm p-2 text-foreground md:hidden"
          onClick={() => setOpen(!open)}
          aria-label="Toggle menu"
        >
          {open ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
        </button>
      </div>

      {open && (
        <motion.div
          initial={{ height: 0, opacity: 0 }}
          animate={{ height: "auto", opacity: 1 }}
          className="border-t border-ink/15 bg-background md:hidden"
        >
          <div className="container space-y-1 py-4">
            {NAV.map((l) => (
              <Link
                key={l.href}
                href={l.href}
                onClick={() => setOpen(false)}
                className="block py-2 font-mono text-[11px] uppercase tracking-[0.18em] text-foreground/70 hover:text-vermillion"
              >
                {l.label}
              </Link>
            ))}
            <div className="flex flex-col gap-2 pt-4">
              <Link
                href="/login"
                className="border border-foreground/30 px-4 py-2 text-center font-mono text-[11px] uppercase tracking-[0.18em]"
              >
                Log in
              </Link>
              <Link
                href="/register"
                className="border border-foreground bg-foreground px-4 py-2 text-center font-mono text-[11px] uppercase tracking-[0.18em] text-background"
              >
                Subscribe →
              </Link>
            </div>
          </div>
        </motion.div>
      )}
    </motion.header>
  )
}
