import type { Metadata, Viewport } from 'next'

export const metadata: Metadata = { title: 'Ask' }

// The keyboard of an Android phone makes the page shorter, so the question box stays above it.
export const viewport: Viewport = { width: 'device-width', initialScale: 1, interactiveWidget: 'resizes-content' }

export default function AskLayout({ children }: { children: React.ReactNode }) {
  return children
}
