import type { Metadata } from "next"
import { ActionLink } from "@/components/landing/action-link"
import { Plain } from "@/components/landing/plain-page"

export const metadata: Metadata = { title: "No record of this page", robots: { index: false } }

export default function NotFound() {
  return (
    <Plain title="No record of this page." text="The address may be wrong, or it was deleted.">
      <ActionLink href="/dashboard">Go to the Brief</ActionLink>
      <ActionLink href="/" tone="outline">Go to the home page</ActionLink>
    </Plain>
  )
}
