---
name: add-frontend-page
description: Use when adding a new Next.js page to InsightFlow's frontend — including pages under app/(app)/ (protected), app/(auth)/ (auth flows), app/d/[slug]/ (public dashboard), or new top-level routes. Encodes the editorial styling system, auth gating, TanStack Query data fetching, api.ts client convention, motion patterns, and the layout shell.
---

# Add a Next.js page to InsightFlow

The frontend uses Next.js 15 App Router with the editorial aesthetic ("Bloomberg Terminal × Wallpaper Magazine"): Fraunces serif + Hanken Grotesk sans + IBM Plex Mono, paper `#FAF7F2` + ink + vermillion `#D2391E` accent.

## 1. Plan first

```
ROUTE: [/datasets/[id]/sql — for example]
GROUP: [(app) protected | (auth) | top-level public]
PURPOSE: [one sentence — what the user does here]
DATA: [list every API call this page needs — read + write]
LOADING STATE: [skeleton | spinner | partial render]
EMPTY STATE: [how to invite the user when there's nothing yet]
ERROR STATE: [toast | inline | full-page]
MUTATIONS: [list — and what they invalidate via React Query]
```

## 2. Pick the right route group

- `app/(auth)/...` — Login / register / password-reset. Renders edge-to-edge with no app chrome.
- `app/(app)/...` — Protected. Wraps in `(app)/layout.tsx` which (TODO) checks session and redirects to `/login` if absent.
- `app/d/[slug]/...` — Public, no auth, server-rendered. For shareable links.
- `app/page.tsx` — Landing page.

## 3. Page file structure

### A — Page component skeleton

```tsx
// app/(app)/datasets/[id]/sql/page.tsx
'use client'

import { useState } from 'react'
import { useRouter, useParams } from 'next/navigation'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { motion } from 'framer-motion'
import { toast } from 'sonner'
import Link from 'next/link'

import { api, ApiError } from '@/lib/api'

export default function SqlEditorPage() {
  const { id } = useParams<{ id: string }>()
  const router = useRouter()
  const qc = useQueryClient()
  const [sql, setSql] = useState('SELECT * FROM data LIMIT 10')

  const { data: dataset, isLoading } = useQuery({
    queryKey: ['dataset', id],
    queryFn: () => api.datasets.get(id),
  })

  const runQuery = useMutation({
    mutationFn: () => api.queries.sql({ dataset_id: id, sql }),
    onSuccess: () => {
      toast.success('Query executed')
      qc.invalidateQueries({ queryKey: ['queries', id] })
    },
    onError: (err) => {
      toast.error(err instanceof ApiError ? err.message : 'Query failed')
    },
  })

  if (isLoading) return <PageSkeleton />
  if (!dataset) return <NotFound />

  return (
    <div className="container py-8">
      <PageHeader title={dataset.name} subtitle="SQL Editor" />
      {/* ... */}
    </div>
  )
}
```

### B — Page chrome (the editorial system)

Standard sections:

```tsx
// Eyebrow + title + tagline
<motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.5 }}>
  <span className="eyebrow">Section A — Inputs</span>
  <h1 className="mt-3 font-serif text-3xl font-light leading-tight tracking-tightest sm:text-4xl"
      style={{ fontVariationSettings: '"opsz" 144' }}>
    Write your <span className="italic text-vermillion">SQL</span>.
  </h1>
</motion.div>
```

Utility classes already defined in `globals.css`:
- `.eyebrow` — small uppercase mono tag (`font-mono text-[10px] uppercase tracking-[0.2em] text-muted-foreground`)
- `.drop-cap` — first-letter big serif drop cap
- `.rule` — full-width 1px ink rule
- `.link` — underline-on-hover ink link
- `.grain` — paper-noise SVG background

Color tokens (Tailwind):
- `bg-paper` / `bg-paper-soft` / `bg-background`
- `text-foreground` (ink) / `text-vermillion` / `text-muted-foreground`
- `border-foreground/20` for subtle dividers

Type:
- `font-serif` — Fraunces (variable, supports `opsz`, `SOFT`, `WONK` axes via `style={{ fontVariationSettings: ... }}`)
- `font-sans` (default) — Hanken Grotesk
- `font-mono` — IBM Plex Mono (for eyebrows, technical labels, footer chrome)

### C — Auth gating

`(app)/layout.tsx` should redirect to `/login` if no token (TODO: not currently checked in `layout.tsx`). Until that's fixed, every `(app)/` page should:

```tsx
useEffect(() => {
  if (!getAccessToken()) router.replace('/login')
}, [router])
```

### D — Data fetching: TanStack Query, NEVER raw fetch

```tsx
// ✅ Correct
const { data, isLoading } = useQuery({
  queryKey: ['datasets'],
  queryFn: api.datasets.list,
  staleTime: 30_000,
})

// ❌ Wrong
useEffect(() => {
  fetch('/api/sources').then(r => r.json()).then(setData)
}, [])
```

For mutations, use `useMutation` + invalidate the cache key:

```tsx
const deleteDataset = useMutation({
  mutationFn: api.datasets.delete,
  onSuccess: () => qc.invalidateQueries({ queryKey: ['datasets'] }),
})
```

### E — API client method (in `lib/api.ts`)

NEVER `fetch()` from a component. Add the call to `api.ts` first:

```typescript
// lib/api.ts
queries: {
  // ...
  sql: (body: { dataset_id: string; sql: string }) =>
    request<{ result_data: { columns: string[]; rows: unknown[][] }; execution_ms: number }>(
      '/queries/sql', { method: 'POST', body: JSON.stringify(body) },
    ),
}
```

## 4. Loading + empty + error states

Every data-driven page needs all three:

```tsx
if (isLoading) {
  return (
    <div className="container py-8 space-y-4">
      <Skeleton className="h-12 w-1/2" />
      <Skeleton className="h-64 w-full" />
    </div>
  )
}

if (!data || data.length === 0) {
  return <EmptyState
    title="No datasets yet"
    cta="Upload your first CSV"
    onClick={() => router.push('/datasets?upload=true')}
  />
}
```

Use `<Skeleton>` from `components/ui/skeleton.tsx` (shadcn).

## 5. Animation

Use `framer-motion` for entry animations on big sections. Keep it subtle:

```tsx
<motion.div
  initial={{ opacity: 0, y: 20 }}
  animate={{ opacity: 1, y: 0 }}
  transition={{ duration: 0.5, ease: [0.25, 0.46, 0.45, 0.94] }}
>
```

Do NOT use R3F — removed due to React 19 incompatibility. Stick to CSS animations and `framer-motion`.

## 6. Toasts: `sonner`

```tsx
import { toast } from 'sonner'

toast.success('Saved')
toast.error('Something went wrong')
toast.info('Processing in background')
```

Already wired in `components/shared/Providers.tsx` via `<Toaster />`.

## 7. CHECK before declaring done

```
□ File at correct route group (app/(app)/ vs (auth)/ vs d/)
□ Uses TanStack Query (or RSC fetch in server components) — NO raw fetch in components
□ api.ts has a typed method for every endpoint this page calls
□ Loading + empty + error states all rendered (not just happy path)
□ Editorial system used (eyebrow, font-serif title with italic vermillion accent)
□ Auth-gated pages redirect to /login if no token
□ Framer-motion entry animation on the main content block (duration 0.5)
□ Toasts via sonner for mutations
□ Mobile responsive — test at 375px viewport (landing pages: down to 375; app: down to 768)
□ Navigated to in a browser; checked Network tab for no 404 / 500 / CORS errors
□ Typecheck clean: cd apps/frontend && npx tsc --noEmit
```
