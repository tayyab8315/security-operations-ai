// Typed API client for the FastAPI backend. Shapes mirror the backend
// response models exactly (backend/app/api/*, app/workflows/graph.py).

export interface CompanyContext {
  id: string
  name: string
  industry: string
  version: number
  assistant_title: string
  runtime: string
  onboarding_enabled: boolean
}
export interface CompanyCandidate {
  id: string
  name: string
  industry: string
  tables: number
  proposal_ready: boolean
  review_ready: boolean
  configuration_checked: boolean
  activation_allowed: boolean
}
export interface CandidateDetail {
  summary: CompanyCandidate
  catalog_sha256: string
  schema: Record<string, unknown>
  proposal: { business_domains: string[]; entities: Record<string, { rule: unknown }>; metric_entities: Record<string, string>; review_questions: string[] } | null
}

export interface TableMeaning {
  business_meaning: string
  row_grain: string
  column_meanings: Record<string, string>
  synonyms: string[]
  review_questions: string[]
}
export interface IntelligenceStatus {
  binding: { company_id: string; profile_version: number; schema_digest: string; scope_digest: string }
  visible_table_count: number
  latest_revision: number
  active_table_count: number
  runtime_enabled: boolean
  proposal_digest: string | null
  proposal_error: boolean
  tables: Record<string, TableMeaning>
  history: Array<{ revision: number; table_count: number; created_at: string; rollback_allowed: boolean; rollback_from: number | null }>
}
export interface Me {
  id: number
  email: string
  role: string
  tenant?: { company_id: string; deployment_id: string; profile_version: number } | null
}

export interface Citation {
  document_title: string
  section: string | null
  page: number | null
  doc_id: number
}

export type DataRow = Record<string, unknown>

export interface ChatResponse {
  conversation_id: number
  answer: string
  route: string
  language: string
  resolved_question: string | null
  citations: Citation[]
  data: DataRow[]
  sql?: string | null
  query_details?: Record<string, unknown> | null
  verification: Record<string, unknown>
  usage: { workflow_llm_calls: number; engine_llm_calls: number }
}

export interface BenchmarkCase {
  id: string
  category: string
  question: string
}
export interface BenchmarkResult {
  id: string
  status: 'passed' | 'failed' | 'reference_error' | 'data_changed' | 'inconclusive'
  reason: string
  elapsed_ms: number
  http_status?: number
  error_kind?: 'http' | 'network_or_transport'
  expected?: DataRow[]
  actual?: DataRow[]
  answer?: string
  route?: string
  language?: string
  resolved_question?: string
  reference_sql?: string
  generated_sql?: string
  usage?: ChatResponse['usage']
  verification?: Record<string, unknown>
  query_details?: Record<string, unknown>
  conversation_id?: number
  candidate_diagnostics?: Array<{ attempt: number; sql: string; stage: string; codes: string[]; requirements?: unknown; revised_requirements?: unknown; correction_reason?: string; review_reason?: string; original_failure_codes?: string[] }>
  dimensions?: { execution: string; projection: string; result: string; semantic: string; empty_match?: boolean }
}

export interface Conversation {
  id: number
  title: string
  created_at: string | null
  updated_at: string | null
  message_count: number
}

export interface ChatMessage {
  id: number
  role: 'user' | 'assistant'
  text: string
  route: string | null
  sql?: string | null
  created_at: string | null
}

export interface DocumentItem {
  id: number
  title: string
  filename: string
  status: string
  chunk_count: number
  allowed_roles: string[]
  owner_id: number
  size: number
  created_at: string | null
}

export interface DocumentQueryResponse {
  status: string
  answer: string | null
  citations: Citation[]
  retrieved: Array<{
    doc_id: number
    title: string
    section: string | null
    page: number | null
    rrf_score: number | null
    dense_score: number | null
  }>
}

export interface SpreadsheetResponse {
  operation: string
  source_rows: number
  filtered_rows?: number
  rows?: DataRow[]
  describe?: Record<string, Record<string, number>>
}

export interface AdminUser {
  id: number
  email: string
  role: string
  business_user_id: number | null
  is_active: boolean
  created_at: string | null
}

export interface AuditEntry {
  id: number
  actor: string
  action: string
  target: string | null
  detail: Record<string, unknown>
  created_at: string | null
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

const TOKEN_KEY = 'secassist.token'
export const SESSION_EXPIRED = 'workspace-session-expired'

export function getToken(): string | null {
  return sessionStorage.getItem(TOKEN_KEY)
}

export function setToken(token: string | null) {
  if (token) sessionStorage.setItem(TOKEN_KEY, token)
  else sessionStorage.removeItem(TOKEN_KEY)
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  const token = getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  if (init.body && typeof init.body === 'string') {
    headers.set('Content-Type', 'application/json')
  }
  const resp = await fetch(path, { ...init, headers })
  if (!resp.ok) {
    let message = `Request failed (${resp.status})`
    try {
      const body = await resp.json()
      const detail = body?.error?.message || body?.detail
      if (typeof detail === 'string') message = detail
    } catch {
      /* keep default message */
    }
    if (resp.status === 401 && path !== '/api/auth/login' && token && getToken() === token) {
      setToken(null)
      window.dispatchEvent(new Event(SESSION_EXPIRED))
    }
    throw new ApiError(resp.status, message)
  }
  const body = await resp.json() as T
  if (path !== '/api/auth/login' && token !== getToken()) throw new ApiError(409, 'Workspace session changed. Please try again.')
  return body
}

export const api = {
  async login(email: string, password: string): Promise<{ role: string }> {
    const body = await request<{ access_token: string; role: string }>(
      '/api/auth/login',
      { method: 'POST', body: JSON.stringify({ email, password }) },
    )
    setToken(body.access_token)
    return body
  },
  me: () => request<Me>('/api/auth/me'),
  companyContext: () => request<CompanyContext>('/api/company/context'),
  databaseIntelligence: () => request<IntelligenceStatus>('/api/admin/database-intelligence'),
  publishTableReview: (body: Record<string, unknown>) =>
    request<{revision: number; table_count: number}>('/api/admin/database-intelligence/publish', {method: 'POST', body: JSON.stringify(body)}),
  rollbackTableReview: (body: Record<string, unknown>) =>
    request<{revision: number; table_count: number}>('/api/admin/database-intelligence/rollback', {method: 'POST', body: JSON.stringify(body)}),
  companyCandidates: () => request<{ candidates: CompanyCandidate[] }>('/api/company/candidates'),
  companyCandidate: (id: string) => request<CandidateDetail>('/api/company/candidates/' + encodeURIComponent(id)),
  reviewCompanyCandidate: (id: string, body: Record<string, unknown>) =>
    request<{ state: string; activation_allowed: boolean }>('/api/company/candidates/' + encodeURIComponent(id) + '/review', { method: 'POST', body: JSON.stringify(body) }),

  benchmarkCases: () => request<{ cases: BenchmarkCase[] }>('/api/benchmark/cases'),
  benchmarkRun: (id: string) => request<BenchmarkResult>(
    '/api/benchmark/cases/' + encodeURIComponent(id) + '/run', { method: 'POST' }),

  listConversations: () =>
    request<{ conversations: Conversation[] }>('/api/chat/conversations'),
  conversationMessages: (id: number) =>
    request<{ conversation_id: number; messages: ChatMessage[] }>(
      `/api/chat/conversations/${id}/messages`,
    ),
  chat: (message: string, conversationId?: number) =>
    request<ChatResponse>('/api/chat', {
      method: 'POST',
      body: JSON.stringify({
        message,
        ...(conversationId ? { conversation_id: conversationId } : {}),
      }),
    }),

  listDocuments: () =>
    request<{ documents: DocumentItem[] }>('/api/documents'),
  async uploadDocument(
    file: File,
    allowedRoles: string[] | null,
  ): Promise<{ id: number; title: string; status: string; chunk_count: number }> {
    const form = new FormData()
    form.append('file', file)
    if (allowedRoles && allowedRoles.length > 0) {
      form.append('allowed_roles', allowedRoles.join(','))
    }
    return request('/api/documents/upload', { method: 'POST', body: form })
  },
  queryDocuments: (question: string) =>
    request<DocumentQueryResponse>('/api/documents/query', {
      method: 'POST',
      body: JSON.stringify({ question }),
    }),
  deleteDocument: (id: number) =>
    request<{ deleted: number }>(`/api/documents/${id}`, { method: 'DELETE' }),

  async analyzeSpreadsheet(
    file: File,
    operation: Record<string, unknown>,
  ): Promise<SpreadsheetResponse> {
    const form = new FormData()
    form.append('file', file)
    form.append('operation', JSON.stringify(operation))
    return request('/api/analysis/spreadsheet', { method: 'POST', body: form })
  },

  adminListUsers: () => request<{ users: AdminUser[] }>('/api/admin/users'),
  adminCreateUser: (body: {
    email: string
    password: string
    role: string
    business_user_id?: number | null
  }) =>
    request<AdminUser>('/api/admin/users', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  adminUpdateUser: (
    id: number,
    body: { role?: string; is_active?: boolean; business_user_id?: number | null },
  ) =>
    request<AdminUser>(`/api/admin/users/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(body),
    }),
  adminRolePermissions: () =>
    request<{ roles: string[]; permissions: Record<string, string[]> }>(
      '/api/admin/role-permissions',
    ),
  adminUpdateRolePermissions: (role: string, permissions: string[]) =>
    request<{ role: string; permissions: string[] }>('/api/admin/role-permissions', {
      method: 'PUT',
      body: JSON.stringify({ role, permissions }),
    }),
  adminAuditLog: (params: { limit?: number; offset?: number; action?: string; actor?: string }) => {
    const q = new URLSearchParams()
    if (params.limit) q.set('limit', String(params.limit))
    if (params.offset) q.set('offset', String(params.offset))
    if (params.action) q.set('action', params.action)
    if (params.actor) q.set('actor', params.actor)
    return request<{ total: number; entries: AuditEntry[] }>(
      `/api/admin/audit-log?${q.toString()}`,
    )
  },
}

export const ROLES = ['admin', 'dispatcher', 'guard', 'client']
