"use client"

import { useEffect } from "react"
import { ActionLink } from "@/components/landing/action-link"
import { Plain } from "@/components/landing/plain-page"
import { action } from "@/components/shared/action"

export default function PageError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  useEffect(() => {
    console.error(error)
  }, [error])
  return (
    <Plain
      title="This page broke."
      text={`Your data is safe. Try again, and if it keeps breaking, reload the page.${error.digest ? ` Reference: ${error.digest}.` : ""}`}
    >
      <button type="button" onClick={reset} className={action("primary", "min-h-12 px-6 text-base")}>Try again</button>
      <ActionLink href="/" tone="outline">Go to the home page</ActionLink>
    </Plain>
  )
}
