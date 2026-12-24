"use client"

import { useWakeServer } from "@/components/shared/waking"

/** The free server sleeps. Knocking on arrival has it ready by the time someone signs up. */
export function WakeServer() {
  useWakeServer()
  return null
}
