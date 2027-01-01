import type { NextConfig } from 'next'
import path from 'path'

const DEV = process.env.NODE_ENV === 'development'
// The same address as in lib/api.ts. Both are fixed when the site is built.
const API = new URL(process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000').origin
const GOOGLE = 'https://accounts.google.com/gsi/'

/**
 * What a page may load, and above all where it may send anything. The sign-in tokens are in
 * localStorage, where every script on the page can read them, so a script that got in must not be able
 * to post them to a server of its own: requests, pictures, frames and forms only reach the places below.
 *
 * What this does not stop. The pages are built ahead of time, so they cannot carry a one-time code for
 * each script of Next's, and inline scripts have to be allowed. A script that is put into the HTML would
 * therefore run. It could act as the person through our own API while the page is open, and it could
 * send the browser to another site with a token in the address, which no rule here covers.
 */
const CSP = Object.entries({
  'default-src': ["'self'"],
  'script-src': ["'self'", "'unsafe-inline'", `${GOOGLE}client`, ...(DEV ? ["'unsafe-eval'"] : [])],
  'connect-src': ["'self'", API, GOOGLE, ...(DEV ? ['ws:'] : [])],
  'style-src': ["'self'", "'unsafe-inline'", `${GOOGLE}style`],
  'img-src': ["'self'", 'data:', 'blob:'],
  'font-src': ["'self'"],
  'frame-src': [GOOGLE],
  'worker-src': ["'self'", 'blob:'],
  'form-action': ["'self'"],
  'frame-ancestors': ["'none'"],
  'object-src': ["'none'"],
  'base-uri': ["'self'"],
}).map(([rule, places]) => `${rule} ${places.join(' ')}`).join('; ')

const HEADERS = [
  // Google's sign-in window has to be able to answer the page that opened it. This goes on every page,
  // because moving from the home page to /login keeps the headers of the page first loaded.
  { key: 'Cross-Origin-Opener-Policy', value: 'same-origin-allow-popups' },
  { key: 'Content-Security-Policy', value: CSP },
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
