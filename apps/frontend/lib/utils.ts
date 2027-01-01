import { clsx, type ClassValue } from "clsx"
import { twMerge } from "tailwind-merge"

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

export function formatBytes(bytes: number, decimals = 1): string {
  if (!bytes) return "0 B"
  const k = 1024
  const sizes = ["B", "KB", "MB", "GB", "TB"]
  const i = Math.floor(Math.log(bytes) / Math.log(k))
  return `${parseFloat((bytes / Math.pow(k, i)).toFixed(decimals))} ${sizes[i]}`
}

/** Parse a server time. Without an offset it is UTC, which `new Date` would read as local. */
export function parseTime(iso: string): Date {
  return new Date(/T/.test(iso) && !/(Z|[+-]\d\d:?\d\d)$/.test(iso) ? `${iso}Z` : iso)
}

/** "tomorrow at 14:30", for the end of a demo. It is never more than a day away. */
export function demoEnds(iso: string | null | undefined): string {
  if (!iso) return "after a day"
  const end = parseTime(iso)
  const day = end.toDateString() === new Date().toDateString() ? "today" : "tomorrow"
  return `${day} at ${end.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })}`
}

export function relativeTime(iso: string | null | undefined): string {
  if (!iso) return ""
  const then = parseTime(iso)
  const diff = Math.floor((Date.now() - then.getTime()) / 1000)
  if (diff < 60) return "just now"
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`
  if (diff < 2592000) return `${Math.floor(diff / 86400)}d ago`
  return then.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })
}

/** Show a measure the way the backend writes it: 25,268 or $25,268, 57.65, 12.5%. */
export function formatMeasure(
  value: number | null | undefined,
  format: string = "number",
  currency = "",
  /** `whole` leaves decimals out, for a small figure in a column of large ones. */
  { signed = false, compact = false, whole = false }: { signed?: boolean; compact?: boolean; whole?: boolean } = {},
): string {
  if (value == null || Number.isNaN(value)) return "n/a"
  const size = Math.abs(value)
  const digits = whole || size >= 1000 || Number.isInteger(value) ? 0 : 2
  const text = size.toLocaleString("en-US", {
    minimumFractionDigits: compact ? 0 : digits,
    maximumFractionDigits: compact ? 1 : digits,
    notation: compact && size >= 10_000 ? "compact" : "standard",
  })
  const sign = value < 0 ? "−" : signed && value > 0 ? "+" : ""
  return `${sign}${format === "currency" ? currency : ""}${text}${format === "percent" ? "%" : ""}`
}

/** From zero there is no percentage. Given the earlier figure, it says that, and not that there was none. */
export function formatChange(pct: number | null | undefined, previous?: number | null): string {
  if (pct == null) return previous === 0 ? "from zero" : "no earlier figure"
  return `${pct > 0 ? "+" : pct < 0 ? "−" : ""}${Math.abs(pct).toFixed(1)}%`
}

/** "2026-12-14" becomes "14 Dec". Read as a plain date, so no time zone can move it. */
export function shortDate(day: string, grain?: string): string {
  const [y, m, d] = day.slice(0, 10).split("-").map(Number)
  const date = new Date(Date.UTC(y, m - 1, d))
  return date.toLocaleDateString("en-GB", {
    timeZone: "UTC",
    month: "short",
    ...(grain === "month" ? { year: "numeric" } : { day: "numeric" }),
  })
}

/** Where to go after signing in. Only paths on this site, so a crafted link cannot send people away. */
export function afterSignIn(): string {
  const next = new URLSearchParams(window.location.search).get("next") ?? ""
  return /^\/[a-z]/i.test(next) && !/^\/(login|register)/.test(next) ? next : "/dashboard"
}
