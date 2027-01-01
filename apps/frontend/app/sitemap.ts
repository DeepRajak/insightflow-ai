import type { MetadataRoute } from "next"
import results from "@/lib/accuracy.json"
import { SITE_URL } from "@/lib/site"

/** The four pages anyone can read. Everything else needs an account or a private link. */
export default function sitemap(): MetadataRoute.Sitemap {
  return [
    { url: SITE_URL },
    { url: `${SITE_URL}/example` },
    { url: `${SITE_URL}/example/chicago` },
    { url: `${SITE_URL}/accuracy`, lastModified: results.measured_on },
  ]
}
