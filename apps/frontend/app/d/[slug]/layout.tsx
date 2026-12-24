import type { Metadata } from 'next'

const title = 'A shared dashboard'
const description = 'Figures and charts somebody shared with you, with the date of the data behind them.'

// A shared link is for the people it was sent to, not for search engines, and it should not
// leak its own address to sites that are linked from it.
export const metadata: Metadata = {
  title,
  description,
  openGraph: { title, description },
  robots: { index: false, follow: false },
  referrer: 'no-referrer',
}

export default function SharedDashboardLayout({ children }: { children: React.ReactNode }) {
  return children
}
