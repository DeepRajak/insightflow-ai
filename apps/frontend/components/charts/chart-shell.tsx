'use client'

/**
 * ChartShell — editorial wrapper around every chart.
 *
 * Provides:
 *   - Eyebrow tag + serif title
 *   - Optional caption (mono, ink-mute)
 *   - "No data" graceful state
 *   - 1px ink rule under title
 *
 * Children render the actual visualization.
 */
import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'

interface ChartShellProps {
  title?: string
  eyebrow?: string
  caption?: string
  children: ReactNode
  /** Render the no-data view if true */
  isEmpty?: boolean
  /** Optional className for the outermost element */
  className?: string
}

export function ChartShell({
  title,
  eyebrow,
  caption,
  children,
  isEmpty = false,
  className,
}: ChartShellProps) {
  return (
    <figure className={cn('w-full', className)}>
      {(eyebrow || title) && (
        <header className="mb-3 flex items-end justify-between gap-4 border-b border-foreground/20 pb-2">
          <div>
            {eyebrow && <span className="eyebrow block">{eyebrow}</span>}
            {title && (
              <h3
                className="mt-1 font-serif text-xl font-light leading-tight tracking-tightest"
                style={{ fontVariationSettings: '"opsz" 144' }}
              >
                {title}
              </h3>
            )}
          </div>
        </header>
      )}

      <div className="relative">
        {isEmpty ? <EmptyChart /> : children}
      </div>

      {caption && (
        <figcaption className="mt-2 font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
          {caption}
        </figcaption>
      )}
    </figure>
  )
}

function EmptyChart() {
  return (
    <div className="flex h-48 flex-col items-center justify-center gap-2 border border-dashed border-foreground/20">
      <div className="font-serif text-3xl italic text-muted-foreground/40">∅</div>
      <p className="font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
        No data returned
      </p>
    </div>
  )
}
