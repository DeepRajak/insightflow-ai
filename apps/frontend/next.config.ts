import type { NextConfig } from 'next'
import path from 'path'

const config: NextConfig = {
  reactStrictMode: true,
  output: 'standalone',
  experimental: {
    typedRoutes: false,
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
