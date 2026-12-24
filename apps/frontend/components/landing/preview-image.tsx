import { readFile } from "node:fs/promises"
import path from "node:path"
import type { ReactNode } from "react"
import { ImageResponse } from "next/og"

/** What a link to the site looks like in a chat. Drawn at build time with the site's own fonts. */
export const PREVIEW = { width: 1200, height: 630 }

const font = (file: string) => readFile(path.join(process.cwd(), "app/fonts/og", file))

export async function previewImage(children: ReactNode) {
  const [heading, text, mono] = await Promise.all([font("gothic-heading.ttf"), font("gothic-text.ttf"), font("mono.ttf")])
  return new ImageResponse(
    (
      <div style={{ display: "flex", width: "100%", height: "100%", padding: 56, background: "#F8F6F2", color: "#0A0A0A", fontFamily: "Text" }}>
        {children}
      </div>
    ),
    {
      ...PREVIEW,
      fonts: [
        { name: "Heading", data: heading, weight: 600 },
        { name: "Text", data: text, weight: 400 },
        { name: "Mono", data: mono, weight: 500 },
      ],
    },
  )
}
