import type { NextConfig } from 'next'
import path from 'path'

// No rule about scripts here: Next, Google's sign-in and three.js would each need exceptions that
// change with their versions. These rules only close doors the site never uses.
const HEADERS = [
  // Google's sign-in window has to be able to answer the page that opened it. This goes on every page,
  // because moving from the home page to /login keeps the headers of the page first loaded.
  { key: 'Cross-Origin-Opener-Policy', value: 'same-origin-allow-popups' },
  { key: 'Content-Security-Policy', value: "frame-ancestors 'none'; object-src 'none'; base-uri 'self'" },
  { key: 'X-Frame-Options', value: 'DENY' },
  { key: 'X-Content-Type-Options', value: 'nosniff' },
  { key: 'Referrer-Policy', value: 'strict-origin-when-cross-origin' },
  { key: 'Permissions-Policy', value: 'camera=(), microphone=(), geolocation=(), payment=(), usb=()' },
]

const config: NextConfig = {
  reactStrictMode: true,
  output: 'standalone',
  poweredByHeader: false,
  experimental: {
    typedRoutes: false,
  },
  async headers() {
    return [{ source: '/:path*', headers: HEADERS }]
  },
  webpack: (cfg) => {
    cfg.resolve.alias = {
      ...cfg.resolve.alias,
      '@': path.resolve(__dirname),
    }
    return cfg
  },
}

export default config
