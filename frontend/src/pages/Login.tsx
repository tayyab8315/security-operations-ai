import { useEffect, useState, type FormEvent } from 'react'
import { useAuth } from '../lib/auth'

export default function Login() {
  const { login } = useAuth()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [visible, setVisible] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [light, setLight] = useState(false)
  useEffect(() => { document.documentElement.dataset.theme = light ? 'light' : 'dark' }, [light])
  async function submit(e: FormEvent) {
    e.preventDefault()
    if (busy) return
    setBusy(true); setError('')
    try { await login(email.trim(), password) }
    catch (err) { setError(err instanceof Error ? err.message : 'Sign in failed') }
    finally { setBusy(false); setPassword('') }
  }
  return <div className="flow-login">
    <header className="login-header"><div className="brand"><span className="brand-mark">✦</span><span>Completing Flow<span className="brand-dot">.</span></span><span className="version">AI</span></div><button className="secondary-button" onClick={() => setLight(!light)}>{light ? 'Dark' : 'Light'} appearance</button></header>
    <div className="login-grid"><section className="login-intro"><span className="eyebrow">INTELLIGENCE, AT YOUR SERVICE</span><div className="login-symbol">✦</div><h1>Your operations.<br/><span>One conversation away.</span></h1><p>Clear answers from your business data and documents. Sign in to your existing company workspace.</p><div className="login-feature"><span>✦</span><div><strong>Business intelligence</strong><small>Read-only answers from authorized company data.</small></div></div><div className="login-feature"><span>▤</span><div><strong>Connected knowledge</strong><small>Explore policies, procedures and uploaded documents.</small></div></div><div className="login-feature"><span>◇</span><div><strong>Protected workspace</strong><small>Existing account permissions and conversation history.</small></div></div></section>
      <form className="login-panel" onSubmit={submit}><span className="eyebrow">WELCOME BACK</span><h2>Sign in to your workspace</h2><p className="muted">Use your existing company account.</p><label htmlFor="login-email">Email address</label><input id="login-email" type="email" autoComplete="username" placeholder="you@company.com" required value={email} onChange={e => setEmail(e.target.value)} /><label htmlFor="login-password">Password</label><div className="password-wrap"><input id="login-password" type={visible?'text':'password'} autoComplete="current-password" required value={password} placeholder="Enter your password" onChange={e => setPassword(e.target.value)} /><button type="button" onClick={() => setVisible(!visible)} aria-label={visible?'Hide password':'Show password'}>{visible?'Hide':'Show'}</button></div>{error && <p className="error-box" role="alert">{error}</p>}<button className="primary-button login-submit" type="submit" disabled={busy}>{busy?'Signing in…':'Sign in →'}</button><p className="login-note">Access is controlled by your company administrator.</p></form>
    </div><footer className="login-footer"><span>Completing Flow · Company workspace</span><span>Read-only insights · Grounded answers</span></footer>
  </div>
}
