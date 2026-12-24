import type { Metadata } from 'next'

import { SettingsNav } from './settings-nav'

// A plain string here would strip the site's name from the titles of the pages below.
export const metadata: Metadata = { title: { default: 'Settings', template: '%s | InsightFlow' } }

export default function SettingsLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="space-y-10">
      <SettingsNav />
      {children}
    </div>
  )
}
