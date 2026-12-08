import { useCallback, useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api, type CompanyContext, type Me } from './lib/api'
import { useAuth } from './lib/auth'
import Login from './pages/Login'
import Documents from './pages/Documents'
import Analysis from './pages/Analysis'
import Admin from './pages/Admin'
import Benchmark from './pages/Benchmark'
import Onboarding from './pages/Onboarding'
import shell from './sentinel/shell.html?raw'
import { mountSentinel, type ToolView } from './sentinel/controller.js'

function Workspace({ user, company, onLogout }: { user: Me; company: CompanyContext; onLogout: () => void }) {
  const host = useRef<HTMLDivElement>(null)
  const [target, setTarget] = useState<HTMLElement | null>(null)
  const [view, setView] = useState<ToolView | null>(null)
  useEffect(() => {
    const el = host.current
    if (!el) return
    el.innerHTML = shell
    const cleanup = mountSentinel(el, { api, user, company, onView: setView, onLogout })
    setTarget(el.querySelector<HTMLElement>('#extra-view'))
    return () => { cleanup(); el.replaceChildren() }
  }, [user, company, onLogout])
  return <>
    <div ref={host} className="sentinel-host" />
    {target && createPortal(<>
      {view === 'documents' && <><span className="eyebrow">KNOWLEDGE / DOCUMENTS</span><h1>Upload your documents.</h1><p className="view-description">Bring your policies and guidance into the conversation.</p><Documents /></>}
      {view === 'analysis' && <><span className="eyebrow">WORKSPACE / ANALYSIS</span><h1>Explore your spreadsheets.</h1><Analysis /></>}
      {view === 'benchmark' && user.role === 'admin' && <Benchmark />}
      {view === 'admin' && user.role === 'admin' && <><span className="eyebrow">WORKSPACE / ADMINISTRATION</span><h1>Manage your workspace.</h1><Admin /></>}
      {view === 'onboarding' && user.role === 'admin' && company.onboarding_enabled && <Onboarding />}
    </>, target)}
  </>
}

export default function App() {
  const { user, loading, logout } = useAuth()
  const queryClient = useQueryClient()
  const company = useQuery({ queryKey: ['company-context', user?.tenant?.deployment_id, user?.tenant?.profile_version, user?.id], queryFn: api.companyContext, enabled: !!user, staleTime: Infinity })
  useEffect(() => {
    if (!user && !loading) { void queryClient.cancelQueries(); queryClient.clear() }
  }, [user, loading, queryClient])
  const signOut = useCallback(() => {
    logout()
    void queryClient.cancelQueries()
    queryClient.clear()
  }, [logout, queryClient])
  if (loading || (user && company.isLoading)) return <div className="login-wrap"><span className="spinner" role="status" aria-label="Loading workspace" /></div>
  if (!user) return <Login />
  if (!company.data) return <div className="login-wrap"><div className="login-card"><h2>Workspace unavailable</h2><p className="muted">Could not load your company configuration.</p><button className="primary-button" onClick={() => company.refetch()}>Retry</button><button className="secondary-button" onClick={signOut}>Sign out</button></div></div>
  if (user.tenant && (company.data.id !== user.tenant.company_id || company.data.version !== user.tenant.profile_version)) return <div className="login-wrap"><div className="login-card"><h2>Workspace configuration changed</h2><p>Sign in again to load your authorized workspace.</p><button className="primary-button" onClick={signOut}>Sign out</button></div></div>
  return <Workspace key={`${company.data.id}:${user.tenant?.deployment_id ?? 'legacy'}:${company.data.version}:${user.id}:${user.role}`} user={user} company={company.data} onLogout={signOut} />
}
