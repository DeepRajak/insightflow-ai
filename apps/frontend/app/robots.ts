import type { MetadataRoute } from "next"
import { SITE_URL } from "@/lib/site"

/**
 * Keeps search engines out of the app itself. Shared links (/s, /d and /invite) are left out of this list on purpose:
 * those pages say "noindex", and a crawler that is not allowed to open them never gets to read that.
 */
export default function robots(): MetadataRoute.Robots {
  return {
    rules: {
      userAgent: "*",
      allow: "/",
      disallow: [
        "/dashboard", "/ask", "/investigations", "/documents", "/goals", "/datasets", "/dashboards", "/settings",
      ],
    },
    sitemap: `${SITE_URL}/sitemap.xml`,
  }
}
