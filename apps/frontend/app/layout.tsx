import type { Metadata, Viewport } from "next"
import { Spline_Sans_Mono } from "next/font/google"
import localFont from "next/font/local"
import "./globals.css"
import { Providers } from "@/components/shared/Providers"
import { SITE_DESCRIPTION, SITE_TITLE, SITE_URL } from "@/lib/site"
import { cn } from "@/lib/utils"

// Special Gothic (OFL, app/fonts/OFL.txt). One file covers weight 400 to 700 and width 75% to 100%.
// Headings use the narrow cut, everything else the regular one.
const gothic = localFont({
  src: "./fonts/special-gothic.woff2",
  weight: "400 700",
  declarations: [{ prop: "font-stretch", value: "75% 100%" }],
  variable: "--font-gothic",
  display: "swap",
  adjustFontFallback: "Arial",
})

// Accented letters outside Latin-1, downloaded only when a page contains one.
const gothicExt = localFont({
  src: "./fonts/special-gothic-ext.woff2",
  weight: "400 700",
  declarations: [
    { prop: "font-stretch", value: "75% 100%" },
    { prop: "unicode-range", value: "U+0100-02BA, U+1E00-1E9F, U+1EF2-1EFF, U+20A0-20AB, U+20AD-20C0" },
  ],
  variable: "--font-gothic-ext",
  display: "swap",
  preload: false,
  adjustFontFallback: false,
})

// Code and keys only. Never for labels or figures.
const code = Spline_Sans_Mono({ subsets: ["latin"], variable: "--font-code", display: "swap" })

export const metadata: Metadata = {
  title: { default: SITE_TITLE, template: "%s | InsightFlow" },
  description: SITE_DESCRIPTION,
  metadataBase: new URL(SITE_URL),
  applicationName: "InsightFlow",
  openGraph: { type: "website", siteName: "InsightFlow", locale: "en_GB" },
  twitter: { card: "summary_large_image" },
}

export const viewport: Viewport = { themeColor: "#F8F6F2" }

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html
      lang="en"
      suppressHydrationWarning
      className={cn(gothic.variable, gothicExt.variable, code.variable)}
    >
      <body className="min-h-screen bg-background font-sans text-foreground antialiased">
        <Providers>{children}</Providers>
      </body>
    </html>
  )
}
