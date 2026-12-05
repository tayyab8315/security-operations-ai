import type { api, CompanyContext, Me } from '../lib/api'
export type ToolView = 'documents' | 'analysis' | 'benchmark' | 'admin' | 'onboarding'
export function mountSentinel(host: HTMLElement, options: { api: typeof api; user: Me; company: CompanyContext; onView: (view: ToolView | null) => void; onLogout: () => void }): () => void
