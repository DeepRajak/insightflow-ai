/* Typed API client — single place for all fetch calls. */

export const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

/** A browser can refuse storage. The public pages still have to open there. */
function stored(area: 'localStorage' | 'sessionStorage', key: string): string | null {
  if (typeof window === 'undefined') return null
  try {
    return window[area].getItem(key)
  } catch {
    return null
  }
}

/** Which workspace requests are for. Empty means the person's own. */
const WORKSPACE = 'ifa_workspace'

/**
 * Each tab keeps its own, so switching in one tab cannot change where another one saves.
 * localStorage only holds where a new tab starts: the workspace of the tab used last.
 */
export function getWorkspaceId(): string | null {
  if (typeof window === 'undefined') return null
  let id = stored('sessionStorage', WORKSPACE)
  if (id === null) {
    id = stored('localStorage', WORKSPACE) ?? ''
    try {
      sessionStorage.setItem(WORKSPACE, id)
    } catch {
      // Read again next time.
    }
  }
  return id || null
}

export function setWorkspaceId(id: string | null) {
  sessionStorage.setItem(WORKSPACE, id ?? '')
  if (id) localStorage.setItem(WORKSPACE, id)
  else localStorage.removeItem(WORKSPACE)
}

export function setTokens(access: string | null, refresh: string | null = null) {
  if (typeof window === 'undefined') return
  if (access) {
    localStorage.setItem('ifa_access', access)
    // A flag, not the token: it only tells the middleware that someone is signed in.
    // It lives as long as the refresh token (7 days), since access is renewed in between.
    document.cookie = 'ifa_access=1; path=/; SameSite=Lax; max-age=604800'
  } else {
    localStorage.removeItem('ifa_access')
    localStorage.removeItem(DEMO)
    setWorkspaceId(null)
    document.cookie = 'ifa_access=; path=/; max-age=0'
  }
  if (refresh) localStorage.setItem('ifa_refresh', refresh)
  else localStorage.removeItem('ifa_refresh')
}

/** Read from storage every time: another tab may have renewed the session or ended it. */
export function getAccessToken(): string | null {
  return stored('localStorage', 'ifa_access')
}

export function getRefreshToken(): string | null {
  return stored('localStorage', 'ifa_refresh')
}

/** The id of whoever the stored session belongs to, or null when nobody is signed in. */
export function signedInAs(): string | null {
  try {
    const claims = (getAccessToken() ?? '').split('.')[1].replace(/-/g, '+').replace(/_/g, '/')
    return JSON.parse(atob(claims)).sub ?? null
  } catch {
    return null
  }
}

/** Since when this browser is in a demo: an account without sign-up, deleted after a day. */
const DEMO = 'ifa_demo'
// Has to match GUEST_HOURS in the API's settings.
const DEMO_LASTS = 24 * 60 * 60_000

export const isDemo = () => stored('localStorage', DEMO) !== null
export const demoIsOver = () => isDemo() && Date.now() - Number(stored('localStorage', DEMO)) > DEMO_LASTS

/** Whoever was signed in here before leaves no workspace behind. */
export function startDemo(tokens: TokenPair) {
  setTokens(null, null)
  setTokens(tokens.access_token, tokens.refresh_token)
  localStorage.setItem(DEMO, String(Date.now()))
}

/** The demo is an account now. It has the same data, so the open workspace stays. */
export function keepDemo(tokens: TokenPair) {
  localStorage.removeItem(DEMO)
  setTokens(tokens.access_token, tokens.refresh_token)
}

/** Ends the session here and on the server. The caller clears its cache and leaves the page. */
export function signOut() {
  const refresh = getRefreshToken()
  if (refresh) api.auth.logout(refresh).catch(() => {})
  setTokens(null, null)
}

export class ApiError extends Error {
  status: number
  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

type Refresh = 'renewed' | 'ended' | 'unavailable'
let _refreshing: Promise<Refresh> | null = null

/**
 * Trade the refresh token for a new pair. Each one works once, so requests that fail together
 * share an attempt, and other tabs wait their turn and then use what the first one stored.
 */
function refreshSession(usedToken: string): Promise<Refresh> {
  // Browsers without locks rely on the server, which accepts a used token for a few seconds.
  _refreshing ??= (navigator.locks
    ? (navigator.locks.request('ifa_refresh', () => renew(usedToken)) as Promise<Refresh>)
    : renew(usedToken)
  ).finally(() => {
    _refreshing = null
  })
  return _refreshing
}

async function renew(usedToken: string): Promise<Refresh> {
  const stored = getAccessToken()
  if (stored && stored !== usedToken) return 'renewed'
  const refresh = getRefreshToken()
  if (!refresh) return 'ended'
  try {
    const res = await fetch(`${API_URL}/api/auth/refresh`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: refresh }),
    })
    // Only a refusal ends the session. A server that is busy or waking up does not.
    if (!res.ok && res.status !== 401) return 'unavailable'
    const pair = (await res.json()) as TokenPair
    // Someone signed out, or in again, while this was on its way. Theirs counts.
    if (getRefreshToken() !== refresh) return getAccessToken() ? 'renewed' : 'ended'
    if (!res.ok) return 'ended'
    setTokens(pair.access_token, pair.refresh_token)
    return 'renewed'
  } catch {
    return 'unavailable'
  }
}

/** FastAPI sends a string for our own errors and a list for validation errors. */
function errorText(detail: unknown, fallback: string): string {
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail) && detail[0]?.msg) return String(detail[0].msg).replace(/^Value error, /, '')
  return fallback
}

/** A 401 from these is about the password or the sign-out itself, not an old token. */
const NO_RENEWAL = /^\/auth\/(login|register|guest|google|logout|options|password\/)/

const NOT_A_MEMBER = 'You are not in that workspace.'

/** A failed connection reaches people as a sentence, not as "Failed to fetch". */
function noAnswer(): never {
  throw new ApiError(
    'The server is not answering. It may be waking up, which takes about a minute. Nothing is lost, so try again.',
    503,
  )
}

/** Post a form and hear how much of it has left, 0 to 1. `fetch` cannot say that. */
function sendForm(
  url: string,
  headers: Record<string, string>,
  body: FormData,
  onSent: (share: number) => void,
): Promise<Response> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', url)
    for (const [name, value] of Object.entries(headers)) xhr.setRequestHeader(name, value)
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) onSent(e.loaded / e.total)
    }
    xhr.onload = () =>
      resolve(
        new Response(xhr.status === 204 ? null : xhr.responseText, {
          status: xhr.status,
          headers: { 'Content-Type': xhr.getResponseHeader('content-type') ?? '' },
        }),
      )
    xhr.onerror = () => reject(new TypeError('The upload did not finish'))
    xhr.send(body)
  })
}

async function request<T>(
  path: string,
  init: RequestInit = {},
  isJson = true,
  retry = true,
  onSent?: (share: number) => void,
): Promise<T> {
  const token = getAccessToken()
  const workspace = getWorkspaceId()
  // Asked now: of several requests that fail together, the first one to notice clears it.
  const demo = isDemo()
  const headers: Record<string, string> = {
    ...(isJson ? { 'Content-Type': 'application/json' } : {}),
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...(workspace ? { 'X-Workspace-Id': workspace } : {}),
    ...((init.headers as Record<string, string>) || {}),
  }
  const url = `${API_URL}/api${path}`
  const res = await (onSent ? sendForm(url, headers, init.body as FormData, onSent) : fetch(url, { ...init, headers })).catch(noAnswer)
  if (res.status === 401 && token && retry && !NO_RENEWAL.test(path)) {
    const session = await refreshSession(token)
    if (session === 'renewed') return request<T>(path, init, isJson, false, onSent)
    if (session === 'unavailable') noAnswer()
    setTokens(null, null)
    if (demo) {
      // Nothing is left to come back to, so the page says that and offers a new one.
      window.location.assign('/login?demo=ended')
      throw new ApiError('This demo has ended and its data is deleted.', 401)
    }
    // The same person usually comes back, to the same page in the same workspace. For anyone else
    // the API refuses that workspace, and they land in their own.
    setWorkspaceId(workspace)
    const { pathname, search } = window.location
    window.location.assign(`/login?next=${encodeURIComponent(pathname + search)}`)
  }
  if (!res.ok) {
    let detail = `That did not work (error ${res.status}). Try again in a moment.`
    try {
      const body = await res.json()
      detail = errorText(body.detail, detail)
    } catch {
      /* ignore */
    }
    if (res.status === 403 && workspace && detail === NOT_A_MEMBER) {
      // Removed from it since the last visit. Go back to their own.
      setWorkspaceId(null)
      window.location.assign('/dashboard')
    }
    throw new ApiError(detail, res.status)
  }
  if (res.status === 204) return undefined as T
  if (res.headers.get('content-type')?.startsWith('text/csv')) return (await res.blob()) as T
  return res.json() as Promise<T>
}

/** Public (no /api prefix) request — for /d/{slug} etc. */
async function publicRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, init).catch(noAnswer)
  if (!res.ok) {
    let detail = `That did not work (error ${res.status}). Try again in a moment.`
    try {
      const body = await res.json()
      detail = errorText(body.detail, detail)
    } catch {
      /* ignore */
    }
    throw new ApiError(detail, res.status)
  }
  return res.json() as Promise<T>
}

// ─── Types ──────────────────────────────────────────────────────────

export interface User {
  id: string
  name: string
  email: string
  provider: string
  plan: string
  created_at: string
  has_password: boolean
  email_verified: boolean
  /** Only for a demo: when it is deleted. */
  ends_at?: string | null
}

export interface AuthOptions {
  google_client_id: string | null
  /** Whether the server can send a reset link. */
  email_reset: boolean
}

export interface TokenPair {
  access_token: string
  refresh_token: string
  token_type: string
  /** Something about the account the person should know now, once. */
  notice?: string | null
}

export interface DatasetListItem {
  id: string
  name: string
  source_type: string
  eda_status: 'pending' | 'running' | 'done' | 'failed'
  row_count: number | null
  col_count: number | null
  created_at: string
  updated_at?: string
  /** When the rows on show were loaded. */
  last_refreshed?: string | null
  /** The made-up shop. */
  is_sample?: boolean
  /** The last date in the data, "2026-12-23". */
  newest_date?: string | null
  /** The most serious difference the last load brought, and how many others there were. */
  changed?: { severity: 'info' | 'warning' | 'critical'; text: string; more: number } | null
  /** Why the last load from the source failed. The rows on show are from the one before. */
  source_error?: string | null
}

export type Cadence = 'hourly' | 'daily' | 'weekly' | 'manual'

export interface MetricItem {
  id: string
  kind: 'dimension' | 'measure'
  name: string
  expression: string
  data_type?: string | null
  format?: string | null
  description?: string | null
}

export interface DatasetDetail extends DatasetListItem {
  schema_info: Record<string, unknown> | null
  eda_report: Record<string, unknown> | null
  ai_summary: string | null
  kpis: Array<{ label: string; value: number | string; unit?: string }> | null
  cleaning_report: { warnings?: string[]; duplicates_removed?: number } & Record<string, unknown> | null
  metrics: MetricItem[]
  context_notes: string | null
  refresh_cadence: string | null
  last_refreshed: string | null
  pulse: Pulse | null
}

export type CheckStatus = 'pass' | 'warn' | 'note' | 'unknown'

/** How an answer was checked. The grade comes from the checks, never from the model. */
export interface Receipt {
  grade: 'verified' | 'checked' | 'review' | 'unanswered'
  checks: Array<{ label: string; status: CheckStatus; detail: string }>
  claims: Array<Record<string, unknown>>
  assumptions: string[]
  written_by: string | null
  /** A plain sentence for now. Ask api.queries.wording for the final one. */
  wording?: 'pending'
  rows_returned?: number
  rows_in_dataset?: number | null
  data_loaded_at?: string | null
  /** The first and last day of the data behind the answer. */
  covers?: { first: string; last: string } | null
}

export type ValueFormat = 'currency' | 'percent' | 'number'

export interface Period {
  start: string
  end: string
  label: string
  phrase: string
}

export interface SeriesPoint {
  period: string
  value: number | null
  /** The data stops partway through this period. */
  unfinished?: boolean
}

export interface PulseMetric {
  key: string
  label: string
  format: ValueFormat
  currency: string
  current: number | null
  previous: number | null
  change_pct: number | null
  series: SeriesPoint[]
  /** The query behind the figure. Missing until the dataset is loaded again. */
  sql?: string | null
}

export interface Pulse {
  metrics: PulseMetric[]
  reason?: 'no_dates' | 'too_short'
  grain?: 'day' | 'week' | 'month'
  period?: Period
  previous_period?: Period
  partial_left_out?: boolean
}

export interface InsightData {
  metric?: string
  metric_label?: string
  format?: ValueFormat
  currency?: string
  grain?: string
  period?: Period
  baseline_period?: Period
  current?: number
  baseline?: number
  change_pct?: number | null
  path?: Array<{ dimension: string; label: string; segment: string; share: number }>
  series?: SeriesPoint[]
}

export interface BriefStory {
  id: string
  dataset_id: string
  dataset_name: string
  kind: string
  severity: 'info' | 'warning' | 'critical'
  text: string
  data: InsightData
  /** When it was found, not today. */
  created_at: string
  investigation_id: string | null
  investigation_title: string | null
  /** The query behind the headline figure. */
  sql?: string | null
}

export type Verdict = 'solid' | 'caution' | 'noise' | 'flat'
export type InvestigationStatus = 'queued' | 'running' | 'done' | 'failed'

export interface Brief {
  generated_at: string
  dataset_count: number
  watching: number
  lead: BriefStory | null
  stories: BriefStory[]
  pulse: Array<Pulse & { dataset_id: string; dataset_name: string; loaded_at: string | null }>
  investigations: Array<{
    id: string
    dataset_id: string
    dataset_name: string
    title: string
    status: InvestigationStatus
    verdict: Verdict | null
    /** What somebody wrote that it turned out to be. */
    outcome?: string | null
    created_at: string
  }>
  goals: Goal[]
  attention: Array<{ dataset_id: string; dataset_name: string; kind: 'failed' | 'quality'; text: string; more?: number }>
  processing: Array<{ dataset_id: string; dataset_name: string }>
  /** Connected sources whose last load failed. Their figures are from the load before. */
  sources?: Array<{ id: string; name: string; error: string }>
  /** Findings that did not fit. They move up as others are dismissed. */
  more_findings?: number
  /** The Brief is already sent to someone, by email, Slack or webhook. */
  delivered?: boolean
}

export interface InvestigationSummary {
  id: string
  dataset_id: string
  title: string
  status: InvestigationStatus
  verdict: Verdict | null
  created_at: string
  completed_at: string | null
  started_by?: string | null
  /** What it turned out to be, in someone's own words. */
  outcome?: string | null
}

export interface SegmentChange {
  segment: string
  current: number | null
  baseline: number | null
  change_pct: number | null
  contribution: number
  share: number | null
  share_of_total?: number
}

export interface Split {
  dimension: string
  label: string
  evidence: string
  segments: SegmentChange[]
  segment_count: number
  other: number
  within?: Array<{ dimension: string; segment: string }>
}

export interface EvidenceItem {
  id: string
  title: string
  /** Missing on a shared link made without the queries. */
  sql?: string
  columns: string[]
  rows: unknown[][]
  followup?: boolean
  /** False when it was run but the write-up does not use it. */
  used?: boolean
}

/** One way another analyst might have worked out the same change. */
export interface OtherWay {
  baseline: string
  records: string
  basis: string
  current: number
  compared_with: number
  change_pct: number
  agrees: boolean
  evidence: string
}

export interface Alternatives {
  /** The segment this is about, when it is not the total. */
  subject: string | null
  /** Only ways that are a different calculation. Older results hold all eighteen combinations. */
  ways: OtherWay[]
  /** The way the headline was worked out, kept apart from the others. */
  main?: OtherWay | null
  direction?: 'up' | 'down'
  agree: number
  total: number
  holds: boolean
  low_pct: number
  high_pct: number
  choices: Record<'baseline' | 'records' | 'basis', Record<string, string>>
}

export type FigureStatus = 'waiting' | 'match' | 'mismatch' | 'depends' | 'unknown'

export interface CheckedFigure {
  id: string
  text: string
  /** Positions in the text, counted in characters. */
  start: number
  end: number
  value: number
  unit: 'percent' | 'times' | 'money' | 'number'
  currency: string | null
  sentence: string
  status: FigureStatus
  readings: Array<{ meaning: string; sql: string; value: number; is_change: boolean; agrees: boolean }>
  reason?: string
  gap_pct?: number | null
  wrong_way?: boolean
  /** Which way the text says it went: down, up, or not said. Missing on older checks. */
  said?: -1 | 0 | 1
}

export type FigureCounts = Record<Exclude<FigureStatus, 'waiting'>, number>

export interface DocumentSummary {
  id: string
  dataset_id: string
  title: string
  status: 'running' | 'done' | 'failed'
  counts: FigureCounts | null
  created_at: string
  completed_at: string | null
  started_by?: string | null
}

export interface DocumentDetail extends DocumentSummary {
  dataset_name: string
  text: string
  result: { figures: CheckedFigure[]; left_out: number; counts: FigureCounts; data_loaded_at?: string | null } | null
  error: string | null
}

export interface HiddenChange {
  region: string | null
  product: string | null
  change_pct: number
}

export interface Hunt {
  outcome: HuntOutcome
  hidden: HiddenChange
  /** How much of the shop's sales the hidden change adds or removes, 0 to 1. */
  share_of_sales: number
  result: InvestigationResult
}

export type HuntOutcome = 'found' | 'partly' | 'doubted' | 'missed' | 'wrong' | 'quiet' | 'false_alarm'

export interface InvestigationResult {
  scope: {
    metric: string
    metric_label: string
    format: ValueFormat
    currency: string
    kind: string
    grain: 'day' | 'week' | 'month'
    current: Period
    baseline: Period
    compare_to: 'previous' | 'year_ago'
  }
  headline: {
    current: number | null
    baseline: number | null
    change: number
    change_pct: number | null
    direction: 'up' | 'down' | 'flat'
    evidence: string
  }
  series: SeriesPoint[]
  drivers: Split[]
  drill: Split[]
  path: Array<{ dimension: string; label: string; segment: string; contribution: number; share: number }>
  checks: Array<{ id: string; title: string; status: CheckStatus; detail: string; evidence: string | null; can_lower?: boolean }>
  /** How many of them would have lowered the grade, had they come out badly. */
  checks_that_can_lower?: number
  /** Missing on investigations made before this check existed. */
  alternatives?: Alternatives | null
  verdict: Verdict
  evidence: EvidenceItem[]
  story: {
    headline: string
    paragraphs: Array<{ text: string; evidence: string[]; source?: 'ai' }>
    next_steps: string[]
    written_by: string
  }
}

export interface Outcome {
  text: string
  /** Null when that person's account is gone. */
  by: string | null
  at: string
}

export interface InvestigationDetail extends Omit<InvestigationSummary, 'outcome'> {
  outcome?: Outcome | null
  /** Earlier investigations of the same measure and place that have an outcome, newest first. */
  earlier?: Array<{ id: string; title: string; period: string; outcome: string }>
  dataset_name: string
  question: string | null
  steps: Array<{ key: string; text: string; at: string }>
  result: InvestigationResult | null
  error: string | null
  /** What it was asked to look at, to run the same again. */
  params?: Partial<Omit<StartInvestigation, 'dataset_id' | 'insight_id'>> | null
  insight_id?: string | null
}

export interface InvestigateOptions {
  available: boolean
  reason?: string
  measures: Array<{ key: string; label: string }>
  grain?: 'day' | 'week' | 'month'
  period?: Period
  previous_period?: Period
}

export interface StartInvestigation {
  dataset_id: string
  metric?: string
  grain?: 'day' | 'week' | 'month'
  period?: string
  compare_to?: 'previous' | 'year_ago'
  /** Only set when a finished or failed run is started again. */
  time_column?: string
  question?: string
  insight_id?: string
}

export interface AIQueryResponse {
  query_id: string
  sql: string
  chart_type: string
  chart_config: Record<string, unknown>
  insight: string
  followups: string[]
  /** left_out: too long to send with a list of answers. Run the SQL to see it. */
  result_data: { columns: string[]; rows: unknown[][]; truncated?: boolean; left_out?: boolean }
  cache_hit: boolean
  evidence: Receipt | null
  is_verified: boolean
  suggest_investigation: boolean
  execution_ms: number | null
  provider: string | null
}

/** One of the person's own questions, with its answer. */
export type AskedQuestion = AIQueryResponse & { question: string; asked_at: string }

/** Calls to an AI model counted towards the workspace's daily limit. A question takes one or two. */
export interface AIUsage {
  used: number
  limit: number
  resets_at: string
}

export interface SQLQueryResponse {
  query_id: string
  result_data: { columns: string[]; rows: unknown[][]; truncated?: boolean }
  execution_ms: number | null
}

export interface QueryHistoryItem {
  id: string
  type: 'ai' | 'sql'
  provider: string | null
  input_text: string | null
  generated_sql: string | null
  chart_config: Record<string, unknown> | null
  ai_insight: string | null
  cache_hit: boolean
  is_pinned: boolean
  verified_at?: string | null
  execution_ms: number | null
  created_at: string
}

export interface DashboardListItem {
  id: string
  name: string
  layout_json: unknown[]
  is_public: boolean
  public_slug: string | null
  share_expires_at?: string | null
  /** Visitors can read the query behind each chart. */
  share_queries?: boolean
  /** What is on it, in order. */
  shows?: string[]
  /** A plain date is the last day in the data. A full time is when the data was loaded. */
  as_of?: string | null
  created_at: string
  updated_at: string
}

/** One measure over the latest full period, as the dataset's own page shows it. */
export interface DashboardFigure {
  label: string
  value: number | null
  change_pct: number | null
  format: ValueFormat
  currency: string
  period: Period | null
  as_of: string | null
  series?: SeriesPoint[]
  grain?: 'day' | 'week' | 'month'
  /** On a public link, only when it was made with the queries. */
  sql?: string | null
}

/** A widget as it was saved. Charts come back with their current result. */
export interface DashboardWidget {
  type: string
  id?: string
  query_id?: string
  input_text?: string | null
  generated_sql?: string | null
  /** On a public link, only when it was made with the queries. */
  sql?: string | null
  chart_config?: Record<string, unknown> | null
  result_data?: { columns: string[]; rows: unknown[][] } | null
  ai_insight?: string | null
  as_of?: string | null
  /** The first and last day of the data behind it, so a month that is not whole can be marked. */
  covers?: [string, string] | null
  /** The answer it showed was deleted. */
  missing?: boolean
  [k: string]: unknown
}

export interface DashboardDetail extends DashboardListItem {
  widgets: DashboardWidget[]
  /** By widget id. Null when the dataset or the measure is gone. */
  figures?: Record<string, DashboardFigure | null>
}

export interface PublicDashboard {
  name: string
  widgets: DashboardWidget[]
  figures?: Record<string, DashboardFigure | null>
  as_of?: string | null
  expires_at?: string | null
  created_at: string
}

export interface DatabaseConnectionPayload {
  name: string
  source_type: 'postgres' | 'mysql'
  host: string
  port: number
  database: string
  username: string
  password: string
  table: string
}

export interface ApiConnectionPayload {
  name: string
  url: string
  method?: string
  headers?: Record<string, string>
  auth_token?: string
  /** Where the records are inside the answer, such as data.items. */
  records_path?: string
}

/** A PDF, being made or finished. */
export interface Report {
  id: string
  name: string
  status: 'generating' | 'done' | 'failed'
  dataset_id: string | null
  investigation_id?: string | null
  pdf_path: string | null
  error: string | null
  created_at: string
  completed_at: string | null
}

export type Role = 'viewer' | 'editor' | 'admin' | 'owner'

export interface WorkspaceItem {
  id: string
  name: string
  role: Role
}

export interface Invite {
  id: string
  email: string
  role: Role
  expires_at: string
}

export interface Team {
  workspace: { id: string; name: string }
  role: Role
  members: Array<{ id: string; name: string; email: string; role: Role; you: boolean; manageable: boolean }>
  invites: Invite[]
}

export interface ActivityEvent {
  id: string
  actor: string
  action: string
  label: string
  target: string | null
  /** Missing on entries made before it was kept. */
  target_id?: string | null
  detail: Record<string, unknown>
  via: 'web' | 'mcp' | 'schedule'
  at: string
}

export interface DeliveryChannel {
  id: string
  kind: 'email' | 'slack' | 'webhook'
  label: string
  cadence: 'daily' | 'weekly'
  only_news: boolean
  active: boolean
  last_error: string | null
  last_sent_at: string | null
  last_checked_at: string | null
}

export type GoalStatus =
  | 'met' | 'missed' | 'on_track' | 'close' | 'behind' | 'likely' | 'unlikely' | 'waiting' | 'broken'

export interface GoalProgress {
  status: GoalStatus
  note: string
  metric_label: string
  format: ValueFormat
  currency: string
  period: { start: string; end: string; label: string }
  as_of: string
  so_far: number
  days_left: number
  pct: number
  forecast: number | null
  low: number | null
  high: number | null
  replays: number
  sql: string
  days: Array<{ day: string; total: number }>
}

export interface Goal {
  id: string
  dataset_id: string
  dataset_name: string
  metric: string
  grain: 'week' | 'month'
  target: number
  direction: 'at_least' | 'at_most'
  /** Only `status` and `note` are there when the status is broken. */
  progress: GoalProgress | null
  created_at: string
}

export interface GoalOptions {
  reason: string | null
  measures: Array<{
    key: string
    label: string
    format: ValueFormat
    currency: string
    recent: Partial<Record<'week' | 'month', Array<{ label: string; value: number }>>>
  }>
}

/** What is built on a dataset. */
export interface DatasetUses {
  investigations: Array<{ id: string; title: string }>
  goals: Array<{ id: string; label: string }>
  dashboards: Array<{ id: string; name: string }>
}

export interface DataLoad {
  loaded_at: string
  rows: number
  compared: boolean
  changes: Array<{ kind: string; severity: 'info' | 'warning' | 'critical'; text: string; column?: string; renamed_to?: string | null }>
}

export interface AiContext {
  context: string
  columns: Array<{ name: string; type: string; hidden: boolean; reason: string | null; source: string | null }>
}

export interface ShareState {
  shared: boolean
  url?: string
  views?: number
  include_receipts?: boolean
  expires_at?: string | null
}

export interface SharedInvestigation {
  title: string
  dataset_name: string
  question: string | null
  completed_at: string | null
  /** When the rows it was worked out from were loaded. */
  data_loaded_at?: string | null
  include_receipts: boolean
  result: InvestigationResult
}

// ─── API ────────────────────────────────────────────────────────────

export const api = {
  auth: {
    register: (body: { name: string; email: string; password: string }) =>
      request<TokenPair>('/auth/register', { method: 'POST', body: JSON.stringify(body) }),
    login: (body: { email: string; password: string }) =>
      request<TokenPair>('/auth/login', { method: 'POST', body: JSON.stringify(body) }),
    /** A temporary account that is ready to use, with the sample shop loading in it. */
    guest: () => request<TokenPair>('/auth/guest', { method: 'POST' }),
    /** Turns the demo into an account. Older sessions end, so it answers with new tokens for this one. */
    keep: (body: { name: string; email: string; password: string }) =>
      request<TokenPair>('/auth/keep', { method: 'POST', body: JSON.stringify(body) }),
    options: () => request<AuthOptions>('/auth/options'),
    /** `code` is what Google's pop-up hands back. */
    google: (code: string) =>
      request<TokenPair>('/auth/google', { method: 'POST', body: JSON.stringify({ code }) }),
    me: () => request<User>('/auth/me'),
    rename: (name: string) => request<User>('/auth/me', { method: 'PATCH', body: JSON.stringify({ name }) }),
    /** Ends every other session, so it answers with new tokens for this one. */
    setPassword: (body: { new_password: string; current_password?: string }) =>
      request<TokenPair>('/auth/password', { method: 'PUT', body: JSON.stringify(body) }),
    forgotPassword: (email: string) =>
      request<{ email_reset: boolean }>('/auth/password/forgot', { method: 'POST', body: JSON.stringify({ email }) }),
    resetPassword: (body: { token: string; new_password: string }) =>
      request<TokenPair>('/auth/password/reset', { method: 'POST', body: JSON.stringify(body) }),
    deleteAccount: (body: { confirm_email: string; password?: string }) =>
      request<{ status: string }>('/auth/me', { method: 'DELETE', body: JSON.stringify(body) }),
    logout: (refreshToken: string) =>
      request<{ status: string }>('/auth/logout', {
        method: 'POST',
        body: JSON.stringify({ refresh_token: refreshToken }),
        // The page is usually on its way out.
        keepalive: true,
      }),
  },
  datasets: {
    list: () => request<DatasetListItem[]>('/sources'),
    get: (id: string) => request<DatasetDetail>(`/sources/${id}`),
    uses: (id: string) => request<DatasetUses>(`/sources/${id}/uses`),
    delete: (id: string) => request<void>(`/sources/${id}`, { method: 'DELETE' }),
    preview: (id: string, limit = 100) =>
      request<{ rows: Record<string, unknown>[]; row_count_total: number | null }>(
        `/sources/${id}/preview?limit=${limit}`,
      ),
    upload: (file: File, onSent?: (share: number) => void) => {
      const form = new FormData()
      form.append('file', file)
      return request<{ dataset_id: string; status: string }>(
        '/sources/upload', { method: 'POST', body: form }, false, true, onSent,
      )
    },
    rename: (id: string, name: string) =>
      request<unknown>(`/sources/${id}`, { method: 'PATCH', body: JSON.stringify({ name }) }),
    setCadence: (id: string, cadence: Cadence) =>
      request<{ status: string; cadence: Cadence }>(`/sources/${id}/cadence`, {
        method: 'PUT',
        body: JSON.stringify({ cadence }),
      }),
    testDatabase: (body: DatabaseConnectionPayload) =>
      request<{ ok: boolean; message: string; tables: string[] | null }>(
        '/sources/database/test',
        { method: 'POST', body: JSON.stringify(body) },
      ),
    connectDatabase: (body: DatabaseConnectionPayload) =>
      request<{ dataset_id: string; status: string }>('/sources/database', {
        method: 'POST',
        body: JSON.stringify(body),
      }),
    testApi: (body: ApiConnectionPayload) =>
      request<{ ok: boolean; message: string }>('/sources/api/test', {
        method: 'POST',
        body: JSON.stringify(body),
      }),
    connectApi: (body: ApiConnectionPayload) =>
      request<{ dataset_id: string; status: string }>('/sources/api', {
        method: 'POST',
        body: JSON.stringify(body),
      }),
    addSample: () =>
      request<{ dataset_id: string; status: string }>('/sources/sample', { method: 'POST' }),
    saveNotes: (id: string, notes: string) =>
      request<{ status: string; notes: string | null }>(`/sources/${id}/notes`, {
        method: 'PUT',
        body: JSON.stringify({ notes }),
      }),
    replaceFile: (id: string, file: File, onSent?: (share: number) => void) => {
      const form = new FormData()
      form.append('file', file)
      return request<{ status: string }>(
        `/sources/${id}/replace`, { method: 'POST', body: form }, false, true, onSent,
      )
    },
    changes: (id: string) => request<DataLoad[]>(`/sources/${id}/changes`),
    aiContext: (id: string) => request<AiContext>(`/sources/${id}/ai-context`),
    setPrivacy: (id: string, hidden: Record<string, boolean>) =>
      request<{ status: string; links_closed?: number }>(`/sources/${id}/privacy`, {
        method: 'PUT',
        body: JSON.stringify({ hidden }),
      }),
    goalOptions: (id: string) => request<GoalOptions>(`/sources/${id}/goals/options`),
    investigateOptions: (id: string) =>
      request<InvestigateOptions>(`/sources/${id}/investigate/options`),
    reprocess: (id: string) =>
      request<{ status: string; dataset_id: string }>(`/sources/${id}/reprocess`, {
        method: 'POST',
      }),
  },
  queries: {
    usage: () => request<AIUsage>('/queries/usage'),
    /** staged: answer as soon as the SQL has run. The wording may then still be pending. */
    ai: (
      body: { dataset_id: string; question: string; conversation_history?: unknown[]; staged?: boolean },
      signal?: AbortSignal,
    ) => request<AIQueryResponse>('/queries/ai', { method: 'POST', body: JSON.stringify(body), signal }),
    /** Safe to repeat. */
    wording: (queryId: string, signal?: AbortSignal) =>
      request<AIQueryResponse>(`/queries/${queryId}/wording`, { method: 'POST', signal }),
    /** The person's own latest questions about a dataset, oldest first. */
    mine: (datasetId: string) => request<AskedQuestion[]>(`/queries/mine?dataset_id=${datasetId}`),
    sql: (body: { dataset_id: string; sql: string }) =>
      request<SQLQueryResponse>('/queries/sql', { method: 'POST', body: JSON.stringify(body) }),
    history: (datasetId: string) =>
      request<QueryHistoryItem[]>(`/queries?dataset_id=${datasetId}&limit=200`),
    /** Says what it should be, so sending it twice changes nothing. */
    verify: ({ queryId, verified }: { queryId: string; verified: boolean }) =>
      request<{ id: string; is_verified: boolean }>(`/queries/${queryId}/verify`, {
        method: 'POST',
        body: JSON.stringify({ verified }),
      }),
  },
  brief: () => request<Brief>('/brief'),
  investigations: {
    list: (datasetId?: string) =>
      request<InvestigationSummary[]>(
        `/investigations${datasetId ? `?dataset_id=${datasetId}` : ''}`,
      ),
    get: (id: string) => request<InvestigationDetail>(`/investigations/${id}`),
    /** Null takes it away again. */
    setOutcome: (id: string, text: string | null) =>
      request<{ outcome: Outcome | null }>(`/investigations/${id}/outcome`, { method: 'PUT', body: JSON.stringify({ text }) }),
    start: (body: StartInvestigation) =>
      request<InvestigationSummary>('/investigations', {
        method: 'POST',
        body: JSON.stringify(body),
      }),
    delete: (id: string) => request<void>(`/investigations/${id}`, { method: 'DELETE' }),
    shareState: (id: string) => request<ShareState>(`/investigations/${id}/share`),
    share: (id: string, body: { days: number | null; include_receipts: boolean }) =>
      request<ShareState>(`/investigations/${id}/share`, { method: 'POST', body: JSON.stringify(body) }),
    unshare: (id: string) => request<ShareState>(`/investigations/${id}/share`, { method: 'DELETE' }),
    shared: (slug: string) => publicRequest<SharedInvestigation>(`/s/${encodeURIComponent(slug)}`),
  },
  documents: {
    list: () => request<DocumentSummary[]>('/documents'),
    get: (id: string) => request<DocumentDetail>(`/documents/${id}`),
    checkText: (body: { dataset_id: string; text: string; title?: string }) =>
      request<DocumentSummary>('/documents', { method: 'POST', body: JSON.stringify(body) }),
    checkFile: (datasetId: string, file: File) => {
      const form = new FormData()
      form.append('dataset_id', datasetId)
      form.append('file', file)
      return request<DocumentSummary>('/documents/file', { method: 'POST', body: form }, false)
    },
    delete: (id: string) => request<{ status: string }>(`/documents/${id}`, { method: 'DELETE' }),
  },
  /** Open to anyone, so no sign-in is sent. */
  accuracy: {
    hide: (body: HiddenChange) =>
      publicRequest<Hunt>('/api/accuracy/try', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      }),
  },
  goals: {
    list: () => request<Goal[]>('/goals'),
    create: (body: Pick<Goal, 'dataset_id' | 'metric' | 'grain' | 'target' | 'direction'>) =>
      request<Goal>('/goals', { method: 'POST', body: JSON.stringify(body) }),
    update: (id: string, target: number) =>
      request<Goal>(`/goals/${id}`, { method: 'PUT', body: JSON.stringify({ target }) }),
    delete: (id: string) => request<void>(`/goals/${id}`, { method: 'DELETE' }),
  },
  workspaces: {
    list: () => request<WorkspaceItem[]>('/workspaces'),
    rename: (name: string) =>
      request<{ id: string; name: string }>('/workspaces/current', { method: 'PUT', body: JSON.stringify({ name }) }),
  },
  team: {
    get: () => request<Team>('/team'),
    invite: (body: { email: string; role: Role }) =>
      request<Invite & { url: string }>('/team/invites', { method: 'POST', body: JSON.stringify(body) }),
    cancelInvite: (id: string) => request<void>(`/team/invites/${id}`, { method: 'DELETE' }),
    setRole: (id: string, role: Role) =>
      request<{ id: string; role: Role }>(`/team/members/${id}`, { method: 'PUT', body: JSON.stringify({ role }) }),
    remove: (id: string) => request<void>(`/team/members/${id}`, { method: 'DELETE' }),
  },
  invites: {
    get: (token: string) =>
      request<{ workspace: string; role: Role; email: string; invited_by: string | null }>(
        `/invites/${encodeURIComponent(token)}`,
      ),
    accept: (token: string) =>
      request<WorkspaceItem>(`/invites/${encodeURIComponent(token)}/accept`, { method: 'POST' }),
  },
  activity: {
    list: (params: { before?: string; area?: string }) => {
      const qs = new URLSearchParams({ limit: '50' })
      if (params.before) qs.set('before', params.before)
      if (params.area) qs.set('area', params.area)
      return request<{ events: ActivityEvent[]; more: boolean }>(`/audit?${qs}`)
    },
    export: () => request<Blob>('/audit/export'),
  },
  delivery: {
    list: () => request<{ channels: DeliveryChannel[]; email_ready: boolean }>('/delivery'),
    preview: () => request<{ subject: string; text: string }>('/delivery/preview'),
    add: (body: {
      kind: DeliveryChannel['kind']; cadence: DeliveryChannel['cadence']; only_news: boolean
      url?: string; user_ids?: string[]
    }) =>
      request<DeliveryChannel & { secret: string | null }>('/delivery', { method: 'POST', body: JSON.stringify(body) }),
    update: (id: string, body: Partial<Pick<DeliveryChannel, 'cadence' | 'only_news' | 'active'>>) =>
      request<DeliveryChannel>(`/delivery/${id}`, { method: 'PUT', body: JSON.stringify(body) }),
    test: (id: string) => request<{ status: string }>(`/delivery/${id}/test`, { method: 'POST' }),
    remove: (id: string) => request<void>(`/delivery/${id}`, { method: 'DELETE' }),
  },
  dashboards: {
    list: () => request<DashboardListItem[]>('/dashboards'),
    get: (id: string) => request<DashboardDetail>(`/dashboards/${id}`),
    create: (body: { name: string }) =>
      request<DashboardListItem>('/dashboards', { method: 'POST', body: JSON.stringify(body) }),
    update: (id: string, body: { name?: string; layout_json?: unknown[]; version?: string | null }) =>
      request<DashboardListItem>(`/dashboards/${id}`, {
        method: 'PUT',
        body: JSON.stringify(body),
      }),
    delete: (id: string) => request<void>(`/dashboards/${id}`, { method: 'DELETE' }),
    /** Puts an answer at the end of the dashboard. A second time changes nothing. */
    addChart: (id: string, queryId: string) =>
      request<{ id: string; name: string }>(`/dashboards/${id}/charts`, { method: 'POST', body: JSON.stringify({ query_id: queryId }) }),
    share: (id: string, body: { days: number | null; include_queries: boolean }) =>
      request<DashboardListItem>(`/dashboards/${id}/share`, { method: 'POST', body: JSON.stringify(body) }),
    unshare: (id: string) => request<DashboardListItem>(`/dashboards/${id}/share`, { method: 'DELETE' }),
  },
  publicDashboards: {
    get: (slug: string) => publicRequest<PublicDashboard>(`/d/${slug}`),
  },
  insights: {
    /** `since` is a time: only what was found after it. */
    unreadCount: (since?: string | null) =>
      request<{ count: number }>(`/insights/unread/count${since ? `?since=${encodeURIComponent(since)}` : ''}`),
    dismiss: (id: string) =>
      request<{ status: string }>(`/insights/${id}/dismiss`, { method: 'POST' }),
    snooze: (id: string, days: number) =>
      request<{ status: string; until: string }>(`/insights/${id}/snooze`, {
        method: 'POST',
        body: JSON.stringify({ days }),
      }),
    /** Undo a dismiss or a snooze. */
    restore: (id: string) =>
      request<{ status: string }>(`/insights/${id}/restore`, { method: 'POST' }),
  },
  metrics: {
    update: (id: string, body: Partial<MetricItem>) =>
      request<MetricItem>(`/metrics/${id}`, { method: 'PUT', body: JSON.stringify(body) }),
  },
  apiKeys: {
    list: () =>
      request<Array<{ id: string; name: string; prefix: string; workspace: string | null; last_used_at: string | null; revoked_at: string | null; created_at: string }>>(
        '/api-keys',
      ),
    create: (body: { name: string }) =>
      request<{ id: string; name: string; prefix: string; plaintext: string }>(
        '/api-keys',
        { method: 'POST', body: JSON.stringify(body) },
      ),
    delete: (id: string) => request<void>(`/api-keys/${id}`, { method: 'DELETE' }),
  },
  /** The PDF of an investigation. The server calls these reports. */
  reports: {
    get: (id: string) => request<Report>(`/reports/${id}`),
    create: (body: { investigation_id: string }) =>
      request<Report>('/reports', { method: 'POST', body: JSON.stringify(body) }),
    downloadUrl: (id: string) =>
      request<{ url: string }>(`/reports/${id}/download`),
  },
} as const
