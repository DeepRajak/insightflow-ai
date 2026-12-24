import type { Metadata } from 'next'

const title = 'An invite to a workspace'
const description = 'Someone asked you to join their workspace in InsightFlow. Open the link to see whose it is and what you will be able to do there.'

// The address holds the invite itself, so keep it out of search engines and out of
// the referrer that other sites see.
export const metadata: Metadata = {
  title,
  description,
  openGraph: { title, description, type: 'website', siteName: 'InsightFlow' },
  twitter: { card: 'summary', title, description },
  robots: { index: false, follow: false },
  referrer: 'no-referrer',
}

export default function InviteLayout({ children }: { children: React.ReactNode }) {
  return children
}
