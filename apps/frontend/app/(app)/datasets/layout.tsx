import type { Metadata } from 'next'

// The template again, because a title without one would drop it for the pages inside.
export const metadata: Metadata = { title: { default: 'Datasets', template: '%s | InsightFlow' } }

export default function DatasetsLayout({ children }: { children: React.ReactNode }) {
  return children
}
