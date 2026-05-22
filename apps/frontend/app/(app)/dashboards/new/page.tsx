'use client'

import { useState } from 'react'
import { useRouter } from 'next/navigation'
import Link from 'next/link'
import { ArrowLeft, Loader2 } from 'lucide-react'
import { toast } from 'sonner'

import { useCreateDashboard } from '@/hooks/use-dashboards'
import { ApiError } from '@/lib/api'

export default function NewDashboardPage() {
  const router = useRouter()
  const create = useCreateDashboard()
  const [name, setName] = useState('')

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    const trimmed = name.trim() || 'Untitled report'
    try {
      const d = await create.mutateAsync({ name: trimmed })
      toast.success('Dashboard created')
      router.push(`/dashboards/${d.id}`)
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'Could not create dashboard')
    }
  }

  return (
    <div className="mx-auto max-w-xl space-y-10">
      <header className="border-b border-foreground/20 pb-6">
        <Link
          href="/dashboards"
          className="eyebrow mb-4 inline-flex items-center gap-1 text-muted-foreground transition-colors hover:text-foreground"
        >
          <ArrowLeft className="h-3 w-3" /> Back to dashboards
        </Link>
        <h1
          className="heading-display mt-2 text-5xl leading-[0.95] tracking-tightest sm:text-6xl"
        >
          New <span className="italic text-vermillion">dashboard</span>
        </h1>
        <p className="mt-3 font-serif text-base italic leading-relaxed text-muted-foreground">
          Give your dashboard a name. You can rename it any time from the builder.
        </p>
      </header>

      <form onSubmit={submit} className="space-y-8">
        <label className="block">
          <span className="eyebrow">Dashboard name</span>
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="e.g. Q2 Revenue Overview"
            autoFocus
            className="mt-3 block w-full border-0 border-b-2 border-foreground/30 bg-transparent px-0 py-2 font-serif text-2xl italic placeholder:text-muted-foreground focus:border-vermillion focus:outline-none focus:ring-0"
          />
        </label>

        <div className="flex gap-3">
          <button
            type="submit"
            disabled={create.isPending}
            className="inline-flex items-center gap-2 border border-foreground bg-foreground px-6 py-3 font-mono text-[10px] uppercase tracking-[0.2em] text-background transition-colors hover:bg-vermillion hover:border-vermillion disabled:opacity-50"
          >
            {create.isPending ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : null}
            Create and open builder
          </button>
          <Link
            href="/dashboards"
            className="inline-flex items-center gap-2 border border-foreground/30 px-6 py-3 font-mono text-[10px] uppercase tracking-[0.2em] text-muted-foreground transition-colors hover:border-foreground hover:text-foreground"
          >
            Cancel
          </Link>
        </div>
      </form>
    </div>
  )
}
