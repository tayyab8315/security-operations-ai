import { useState } from 'react'
import { useAuth } from './lib/auth'
import Login from './pages/Login'
import Chat from './pages/Chat'
import Documents from './pages/Documents'
import Analysis from './pages/Analysis'
import Admin from './pages/Admin'
import Benchmark from './pages/Benchmark'

type View = 'chat' | 'documents' | 'analysis' | 'admin' | 'benchmark'

const NAV: Array<{ key: View; label: string; adminOnly?: boolean }> = [
  { key: 'chat', label: 'Chat' },
  { key: 'documents', label: 'Documents' },
  { key: 'analysis', label: 'Spreadsheet analysis' },
  { key: 'admin', label: 'Admin', adminOnly: true },
  { key: 'benchmark', label: 'Benchmark', adminOnly: true },
]

export default function App() {
  const { user, loading, logout } = useAuth()
  const [view, setView] = useState<View>('chat')

  if (loading) {
    return (
      <div className="login-wrap">
        <span className="spinner" aria-label="Loading" />
      </div>
    )
  }

  // Route guard: everything except the login screen requires a session.
  if (!user) return <Login />

  return (
    <div className="app-shell">
      <header className="topbar">
        <span className="brand">Security Assistant</span>
        <nav aria-label="Main">
          {NAV.filter((n) => !n.adminOnly || user.role === 'admin').map((n) => (
            <button
              key={n.key}
              className={view === n.key ? 'active' : ''}
              onClick={() => setView(n.key)}
            >
              {n.label}
            </button>
          ))}
        </nav>
        <span className="spacer" />
        <span className="small muted">
          {user.email} · {user.role}
        </span>
        <button onClick={logout}>Log out</button>
      </header>
      <div className="main">
        {view === 'chat' && <Chat />}
        {view === 'documents' && <Documents />}
        {view === 'analysis' && <Analysis />}
        {view === 'admin' && user.role === 'admin' && <Admin />}
        {view === 'benchmark' && user.role === 'admin' && <Benchmark />}
      </div>
    </div>
  )
}
