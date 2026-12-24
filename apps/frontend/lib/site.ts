/** Where the site lives and who made it. Everything here comes from the environment. */

const link = (value: string | undefined) => (value && /^https:\/\/\S+$/.test(value.trim()) ? value.trim().replace(/\/+$/, '') : null)

/**
 * Public address, without a slash at the end. Vercel sets the production domain by itself;
 * NEXT_PUBLIC_SITE_URL wins, for a custom one. For server code: the Vercel value never reaches the browser.
 */
export const SITE_URL = (
  process.env.NEXT_PUBLIC_SITE_URL ||
  (process.env.VERCEL_PROJECT_PRODUCTION_URL ? `https://${process.env.VERCEL_PROJECT_PRODUCTION_URL}` : 'http://localhost:3000')
).replace(/\/+$/, '')

/** Public source code. "GitHub" and "Read the code" show only when this is set. */
export const REPO_URL = link(process.env.NEXT_PUBLIC_REPO_URL)

/** "Designed and built by" shows only when this is set. */
export const AUTHOR = process.env.NEXT_PUBLIC_AUTHOR?.trim() || null

/** The author's own page, or whoever owns the repository on GitHub. */
export const AUTHOR_URL =
  link(process.env.NEXT_PUBLIC_AUTHOR_URL) ?? REPO_URL?.match(/^https:\/\/github\.com\/[^/]+/)?.[0] ?? null

export const SITE_TITLE = 'InsightFlow: the analyst that shows its receipts'
export const SITE_DESCRIPTION =
  'InsightFlow finds what changed in your data, works out which part accounts for it, tries to prove itself wrong, and links every figure to the query behind it.'
