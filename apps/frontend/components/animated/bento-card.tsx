"use client"

import { ArrowRight } from "lucide-react"
import Link from "next/link"
import { motion } from "framer-motion"
import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"

interface BentoGridProps {
  children: React.ReactNode
  className?: string
}

export function BentoGrid({ children, className }: BentoGridProps) {
  return (
    <div className={cn("grid w-full auto-rows-[22rem] grid-cols-1 gap-4 md:grid-cols-3", className)}>
      {children}
    </div>
  )
}

interface BentoCardProps {
  name: string
  className?: string
  background?: React.ReactNode
  Icon: React.ComponentType<{ className?: string }>
  description: string
  href?: string
  cta?: string
}

export function BentoCard({
  name,
  className,
  background,
  Icon,
  description,
  href,
  cta,
}: BentoCardProps) {
  return (
    <motion.div
      whileHover={{ y: -4 }}
      transition={{ type: "spring", stiffness: 300, damping: 30 }}
      className={cn(
        "group relative col-span-1 flex flex-col justify-between overflow-hidden rounded-xl border border-border bg-card",
        "shadow-[0_0_0_1px_rgba(0,0,0,0)_inset] transition-all duration-300 hover:shadow-[0_20px_60px_-15px_hsl(252_87%_67%_/_0.25)]",
        className,
      )}
    >
      <div className="absolute inset-0">{background}</div>
      <div className="pointer-events-none absolute inset-x-0 bottom-0 h-1/2 bg-gradient-to-t from-card via-card/80 to-transparent" />

      <div className="pointer-events-none z-10 flex transform-gpu flex-col gap-1 p-6 transition-all duration-300 group-hover:-translate-y-6">
        <Icon className="h-10 w-10 origin-left text-primary transition-transform duration-300 group-hover:scale-90" />
        <h3 className="text-xl font-semibold">{name}</h3>
        <p className="max-w-md text-sm leading-relaxed text-muted-foreground">{description}</p>
      </div>

      {href && cta && (
        <div className="pointer-events-none absolute bottom-0 z-10 flex w-full translate-y-10 transform-gpu flex-row items-center p-4 opacity-0 transition-all duration-300 group-hover:translate-y-0 group-hover:opacity-100">
          <Button asChild variant="ghost" size="sm" className="pointer-events-auto gap-1">
            <Link href={href}>
              {cta} <ArrowRight className="h-3 w-3" />
            </Link>
          </Button>
        </div>
      )}

      <div className="pointer-events-none absolute inset-0 transform-gpu transition-all duration-300 group-hover:bg-primary/[0.03]" />
    </motion.div>
  )
}
