import type { Metadata } from 'next'

const title = 'An investigation, shared with you'
const description =
  'What changed in the data, where it came from, and what was done to prove it wrong. Every figure comes with where it was read from.'

// A shared link is for the people it was sent to, not for search engines, and it should not
// leak its own address to sites that are linked from it. The preview in a chat says what it is
// without saying what was found, because previews are kept by whoever shows them.
export const metadata: Metadata = {
  title,
  description,
  openGraph: { title, description, type: 'article', siteName: 'InsightFlow' },
  twitter: { card: 'summary', title, description },
  robots: { index: false, follow: false },
  referrer: 'no-referrer',
}

export default function SharedLayout({ children }: { children: React.ReactNode }) {
  return children
}
