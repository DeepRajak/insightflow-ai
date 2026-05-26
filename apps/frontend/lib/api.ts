/* Typed API client — single place for all fetch calls. */

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

let _accessToken: string | null = null
let _refreshToken: string | null = null

export function setTokens(access: string | null, refresh: string | null = null) {
  _accessToken = access
  _refreshToken = refresh
  if (typeof window !== 'undefined') {
    if (access) {
      localStorage.setItem('ifa_access', access)
      // Short-lived cookie so Next.js middleware can gate protected routes server-side.
      // 900s = 15 min, matches JWT_ACCESS_TOKEN_EXPIRE_MINUTES.
      document.cookie = `ifa_access=${access}; path=/; SameSite=Strict; max-age=900`
    } else {
      localStorage.removeItem('ifa_access')
      document.cookie = 'ifa_access=; path=/; max-age=0'
    }
    if (refresh) localStorage.setItem('ifa_refresh', refresh)
    else localStorage.removeItem('ifa_refresh')
  }
}

/** Back-compat — newer callers should use setTokens. */
export function setAccessToken(token: string | null) {
  setTokens(token, _refreshToken)
}

export function getAccessToken(): string | null {
  if (_accessToken) return _accessToken
  if (typeof window !== 'undefined') {
    _accessToken = localStorage.getItem('ifa_access')
  }
  return _accessToken
}

export function getRefreshToken(): string | null {
  if (_refreshToken) return _refreshToken
  if (typeof window !== 'undefined') {
    _refreshToken = localStorage.getItem('ifa_refresh')
  }
  return _refreshToken
}

export class ApiError extends Error {
  status: number
  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

async function request<T>(path: string, init: RequestInit = {}, isJson = true): Promise<T> {
  const token = getAccessToken()
  const headers: Record<string, string> = {
    ...(isJson ? { 'Content-Type': 'application/json' } : {}),
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...((init.headers as Record<string, string>) || {}),
  }
  const res = await fetch(`${API_URL}/api${path}`, { ...init, headers })
  if (!res.ok) {
    let detail = `Request failed (${res.status})`
    try {
      const body = await res.json()
      detail = body.detail || detail
    } catch {
      /* ignore */
    }
    throw new ApiError(detail, res.status)
  }
  if (res.status === 204) return undefined as T
  return res.json() as Promise<T>
}

/** Public (no /api prefix) request — for /d/{slug} etc. */
async function publicRequest<T>(path: string): Promise<T> {
  const res = await fetch(`${API_URL}${path}`)
  if (!res.ok) {
    let detail = `Request failed (${res.status})`
    try {
      const body = await res.json()
      detail = body.detail || detail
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
}

export interface TokenPair {
  access_token: string
  refresh_token: string
  token_type: string
}

export interface DatasetListItem {
  id: string
  name: string
  source_type: string
  eda_status: 'pending' | 'running' | 'done' | 'failed'
  row_count: number | null
  col_count: number | null
  created_at: string
}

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
  cleaning_report: Record<string, unknown> | null
  metrics: MetricItem[]
}

export interface AIQueryResponse {
  query_id: string
  sql: string
  chart_type: string
  chart_config: Record<string, unknown>
  insight: string
  followups: string[]
  result_data: { columns: string[]; rows: unknown[][] }
  confidence: number | null
  cache_hit: boolean
  execution_ms: number | null
  provider: string | null
}

export interface SQLQueryResponse {
  query_id: string
  result_data: { columns: string[]; rows: unknown[][] }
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
  execution_ms: number | null
  created_at: string
}

export interface DashboardListItem {
  id: string
  name: string
  layout_json: unknown[]
  is_public: boolean
  public_slug: string | null
  created_at: string
  updated_at: string
}

export interface DashboardDetail extends DashboardListItem {
  widgets: Array<{
    type: string
    query_id?: string
    input_text?: string
    generated_sql?: string
    chart_config?: Record<string, unknown>
    result_data?: { columns: string[]; rows: unknown[][] }
    ai_insight?: string
    [k: string]: unknown
  }>
}

export interface PublicDashboard {
  name: string
  widgets: DashboardDetail['widgets']
  created_at: string
}

export interface Insight {
  id: string
  dataset_id: string
  workspace_id: string
  kind: string
  severity: 'info' | 'warning' | 'critical'
  narrative: string
  evidence_sql: string | null
  evidence_data: Record<string, unknown> | null
  suggested_action: string | null
  delivered_via: string[]
  dismissed_at: string | null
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
}

export interface Report {
  id: string
  name: string
  status: 'generating' | 'done' | 'failed'
  dataset_id: string | null
  dashboard_id: string | null
  pdf_path: string | null
  error: string | null
  created_at: string
  completed_at: string | null
}

// ─── API ────────────────────────────────────────────────────────────

export const api = {
  auth: {
    register: (body: { name: string; email: string; password: string }) =>
      request<TokenPair>('/auth/register', { method: 'POST', body: JSON.stringify(body) }),
    login: (body: { email: string; password: string }) =>
      request<TokenPair>('/auth/login', { method: 'POST', body: JSON.stringify(body) }),
    google: (credential: string) =>
      request<TokenPair>('/auth/google', {
        method: 'POST',
        body: JSON.stringify({ credential }),
      }),
    me: () => request<User>('/auth/me'),
    logout: (refreshToken: string) =>
      request<void>('/auth/logout', {
        method: 'POST',
        body: JSON.stringify({ refresh_token: refreshToken }),
      }),
  },
  datasets: {
    list: () => request<DatasetListItem[]>('/sources'),
    get: (id: string) => request<DatasetDetail>(`/sources/${id}`),
    delete: (id: string) => request<void>(`/sources/${id}`, { method: 'DELETE' }),
    preview: (id: string, limit = 100) =>
      request<{ rows: Record<string, unknown>[]; row_count_total: number | null }>(
        `/sources/${id}/preview?limit=${limit}`,
      ),
    upload: async (file: File, name?: string) => {
      const form = new FormData()
      form.append('file', file)
      const qs = name ? `?name=${encodeURIComponent(name)}` : ''
      return request<{ dataset_id: string; status: string }>(
        `/sources/upload${qs}`,
        { method: 'POST', body: form },
        false,
      )
    },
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
    reprocess: (id: string) =>
      request<{ status: string; dataset_id: string }>(`/sources/${id}/reprocess`, {
        method: 'POST',
      }),
  },
  queries: {
    ai: (body: { dataset_id: string; question: string; conversation_history?: unknown[] }) =>
      request<AIQueryResponse>('/queries/ai', { method: 'POST', body: JSON.stringify(body) }),
    sql: (body: { dataset_id: string; sql: string }) =>
      request<SQLQueryResponse>('/queries/sql', { method: 'POST', body: JSON.stringify(body) }),
    history: (datasetId: string) =>
      request<QueryHistoryItem[]>(`/queries?dataset_id=${datasetId}`),
    pin: (queryId: string) =>
      request<{ id: string; is_pinned: boolean }>(`/queries/${queryId}/pin`, { method: 'POST' }),
  },
  dashboards: {
    list: () => request<DashboardListItem[]>('/dashboards'),
    get: (id: string) => request<DashboardDetail>(`/dashboards/${id}`),
    create: (body: { name: string }) =>
      request<DashboardListItem>('/dashboards', { method: 'POST', body: JSON.stringify(body) }),
    update: (id: string, body: { name?: string; layout_json?: unknown[] }) =>
      request<DashboardListItem>(`/dashboards/${id}`, {
        method: 'PUT',
        body: JSON.stringify(body),
      }),
    delete: (id: string) => request<void>(`/dashboards/${id}`, { method: 'DELETE' }),
    toggleShare: (id: string) =>
      request<DashboardListItem>(`/dashboards/${id}/share`, { method: 'POST' }),
  },
  publicDashboards: {
    get: (slug: string) => publicRequest<PublicDashboard>(`/d/${slug}`),
  },
  insights: {
    list: (params?: { datasetId?: string; severity?: string; includeDismissed?: boolean }) => {
      const qs = new URLSearchParams()
      if (params?.datasetId) qs.set('dataset_id', params.datasetId)
      if (params?.includeDismissed) qs.set('include_dismissed', 'true')
      const q = qs.toString()
      return request<Insight[]>(`/insights${q ? `?${q}` : ''}`)
    },
    unreadCount: () => request<{ count: number }>('/insights/unread/count'),
    dismiss: (id: string) =>
      request<{ status: string }>(`/insights/${id}/dismiss`, { method: 'POST' }),
    snooze: (id: string, days: number) =>
      request<{ status: string }>(`/insights/${id}/snooze`, {
        method: 'POST',
        body: JSON.stringify({ days }),
      }),
    run: (datasetId: string) =>
      request<{ status: string; dataset_id: string }>(`/insights/run?dataset_id=${datasetId}`, {
        method: 'POST',
      }),
  },
  metrics: {
    list: (datasetId: string) => request<MetricItem[]>(`/sources/${datasetId}/metrics`),
    create: (
      datasetId: string,
      body: { kind: 'dimension' | 'measure'; name: string; expression: string; description?: string; format?: string },
    ) =>
      request<MetricItem>(`/sources/${datasetId}/metrics`, {
        method: 'POST',
        body: JSON.stringify(body),
      }),
    update: (id: string, body: Partial<MetricItem>) =>
      request<MetricItem>(`/metrics/${id}`, { method: 'PUT', body: JSON.stringify(body) }),
    delete: (id: string) => request<void>(`/metrics/${id}`, { method: 'DELETE' }),
    autogenerate: (datasetId: string) =>
      request<MetricItem[]>(`/sources/${datasetId}/metrics/autogenerate`, { method: 'POST' }),
    yaml: (datasetId: string) =>
      request<{ yaml: string }>(`/sources/${datasetId}/metrics/yaml`),
  },
  apiKeys: {
    list: () =>
      request<Array<{ id: string; name: string; prefix: string; last_used_at: string | null; created_at: string }>>(
        '/api-keys',
      ),
    create: (body: { name: string }) =>
      request<{ id: string; name: string; prefix: string; plaintext: string }>(
        '/api-keys',
        { method: 'POST', body: JSON.stringify(body) },
      ),
    delete: (id: string) => request<void>(`/api-keys/${id}`, { method: 'DELETE' }),
  },
  reports: {
    list: () =>
      request<Report[]>('/reports'),
    get: (id: string) => request<Report>(`/reports/${id}`),
    create: (body: {
      name: string
      dataset_id?: string
      dashboard_id?: string
      options?: { include_kpis?: boolean; include_summary?: boolean; include_insights?: boolean; include_preview?: boolean }
    }) =>
      request<Report>('/reports', { method: 'POST', body: JSON.stringify(body) }),
    delete: (id: string) => request<void>(`/reports/${id}`, { method: 'DELETE' }),
    downloadUrl: (id: string) =>
      request<{ url: string }>(`/reports/${id}/download`),
  },
} as const
