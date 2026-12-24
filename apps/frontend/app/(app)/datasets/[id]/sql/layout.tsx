import type { Metadata } from 'next'

export const metadata: Metadata = { title: 'SQL editor' }

export default function SqlLayout({ children }: { children: React.ReactNode }) {
  return children
}
