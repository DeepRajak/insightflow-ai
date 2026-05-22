import type { Metadata } from "next"
import { Fraunces, Hanken_Grotesk, IBM_Plex_Mono } from "next/font/google"
import "./globals.css"
import { Providers } from "@/components/shared/Providers"
import { cn } from "@/lib/utils"

const fraunces = Fraunces({
  subsets: ["latin"],
  variable: "--font-fraunces",
  display: "swap",
  style: ["normal", "italic"],
  axes: ["opsz", "SOFT", "WONK"],
})

const hanken = Hanken_Grotesk({
  subsets: ["latin"],
  variable: "--font-hanken",
  display: "swap",
  // Variable font — no weight needed; all weights available via font-weight CSS
})

const plexMono = IBM_Plex_Mono({
  subsets: ["latin"],
  weight: ["400", "500", "600"],
  variable: "--font-plex-mono",
  display: "swap",
})

export const metadata: Metadata = {
  title: "InsightFlow — A publication for people who ask their data questions",
  description:
    "AI-powered data analytics. Upload a CSV, ask in plain English, get a chart and an insight — with the SQL trail to prove it.",
  metadataBase: new URL("http://localhost:3000"),
}

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html
      lang="en"
      suppressHydrationWarning
      className={cn(fraunces.variable, hanken.variable, plexMono.variable)}
    >
      <body className="min-h-screen bg-background font-sans text-foreground antialiased">
        <Providers>{children}</Providers>
      </body>
    </html>
  )
}
