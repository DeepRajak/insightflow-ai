'use client'

import { ArrowDownRight, ArrowUpRight } from 'lucide-react'
import { formatNumber } from '@/lib/utils'
import type { KpiWidget } from '../types'

interface Props {
  widget: KpiWidget
  editable: boolean
  onUpdate: (config: Partial<KpiWidget['config']>) => void
}

export function KpiWidgetBody({ widget, editable, onUpdate }: Props) {
  const { label, value, unit, delta } = widget.config
  const numericValue = typeof value === 'number' ? value : Number(value)

  if (editable) {
    return (
      <div className="space-y-2">
        <input
          value={label}
          onChange={(e) => onUpdate({ label: e.target.value })}
          placeholder="Label"
          className="block w-full border-0 border-b border-foreground/30 bg-transparent px-0 py-1 font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground focus:border-vermillion focus:outline-none focus:ring-0"
        />
        <input
          value={String(value)}
          onChange={(e) => onUpdate({ value: e.target.value })}
          placeholder="Value"
          className="block w-full border-0 border-b border-foreground/30 bg-transparent px-0 py-1 font-serif text-3xl font-light italic tabular focus:border-vermillion focus:outline-none focus:ring-0"
        />
        <div className="grid grid-cols-2 gap-2">
          <input
            value={unit ?? ''}
            onChange={(e) => onUpdate({ unit: e.target.value })}
            placeholder="Unit (optional)"
            className="block w-full border-0 border-b border-foreground/30 bg-transparent px-0 py-1 font-mono text-[10px] uppercase tracking-[0.18em] focus:border-vermillion focus:outline-none focus:ring-0"
          />
          <input
            value={delta ?? ''}
            onChange={(e) => onUpdate({ delta: e.target.value === '' ? undefined : Number(e.target.value) })}
            placeholder="Δ%"
            type="number"
            className="block w-full border-0 border-b border-foreground/30 bg-transparent px-0 py-1 font-mono text-[10px] uppercase tracking-[0.18em] focus:border-vermillion focus:outline-none focus:ring-0"
          />
        </div>
      </div>
    )
  }

  return (
    <div className="space-y-2">
      <div
        className="font-serif text-5xl font-light leading-none tabular"
        style={{ fontVariationSettings: '"opsz" 144' }}
      >
        {Number.isFinite(numericValue) ? formatNumber(numericValue) : String(value)}
        {unit && (
          <span className="ml-1.5 font-mono text-base uppercase tracking-[0.18em] text-muted-foreground">
            {unit}
          </span>
        )}
      </div>
      {delta != null && (
        <div
          className={`inline-flex items-center gap-1 font-mono text-[10px] uppercase tracking-[0.18em] ${
            delta >= 0 ? 'text-forest' : 'text-vermillion'
          }`}
        >
          {delta >= 0 ? <ArrowUpRight className="h-3 w-3" /> : <ArrowDownRight className="h-3 w-3" />}
          {Math.abs(delta).toFixed(1)}% vs last
        </div>
      )}
    </div>
  )
}
