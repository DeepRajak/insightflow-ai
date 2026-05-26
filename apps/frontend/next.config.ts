import type { NextConfig } from 'next'
import path from 'path'

const config: NextConfig = {
  reactStrictMode: true,
  output: 'standalone',
  experimental: {
    typedRoutes: false,
  },
  // Allow Google OAuth popups to communicate back to the opener.
  // Vercel injects COOP: same-origin by default; same-origin-allow-popups lets
  // our page read .closed on the popup it opened without fully disabling COOP.
  async headers() {
    return [
      {
        source: '/(login|register)',
        headers: [
          {
            key: 'Cross-Origin-Opener-Policy',
            value: 'same-origin-allow-popups',
          },
        ],
      },
    ]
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
