import { FormEvent, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { Archive, ArrowRight, LockKeyhole } from 'lucide-react'
import { useAuth } from '../auth/AuthProvider'
import { ApiError } from '../services/api'

export function LoginPage() {
  const { login } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const submit = async (event: FormEvent) => {
    event.preventDefault(); setError(''); setBusy(true)
    try {
      await login(email, password)
      const state = location.state as { from?: string } | null
      navigate(state?.from ?? '/dashboard', { replace: true })
    } catch (reason) {
      setError(reason instanceof ApiError && reason.status === 401
        ? 'Those credentials could not be verified.'
        : reason instanceof Error ? reason.message : 'Sign in could not be completed.')
    } finally { setBusy(false) }
  }
  return <main className="login-screen">
    <section className="login-story"><div className="login-brand"><span className="brand-symbol"><Archive size={21} /></span><span><b>Archive</b><small>INTELLIGENCE</small></span></div>
      <div className="story-copy"><span className="eyebrow">A careful reading of the past</span><h1>History deserves<br /><em>the whole story.</em></h1>
        <p>One considered workspace for archival documents, machine recognition and human verification.</p></div>
      <div className="story-foot"><span>PRIVATE ARCHIVE WORKSPACE</span><span>EST. 2026</span></div>
      <div className="story-graphic" aria-hidden="true"><span className="graphic-line" /><span className="graphic-orbit" /><span className="graphic-index">01 — 03</span></div>
    </section>
    <section className="login-panel"><div className="login-form-wrap"><span className="eyebrow">Secure access</span><h2>Welcome back</h2><p className="muted">Sign in with your assigned archive account.</p>
      <form onSubmit={submit} className="stack-form">
        <label className="field-label">Email address<input type="email" autoComplete="username" required value={email} onChange={(event) => setEmail(event.target.value)} placeholder="name@institution.org" /></label>
        <label className="field-label">Password<input type="password" autoComplete="current-password" required value={password} onChange={(event) => setPassword(event.target.value)} placeholder="Enter your password" /></label>
        {error && <div className="form-error" role="alert"><LockKeyhole size={16} />{error}</div>}
        <button className="button button-primary login-submit" type="submit" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}<ArrowRight size={17} /></button>
      </form>
      <div className="login-note"><LockKeyhole size={15} /><span>Session protected with secure, project-scoped access.</span></div>
      <p className="login-help">Need an account? Ask an archive administrator to provision access.</p>
    </div><div className="login-panel-foot">Historical Document AI <span>•</span> Local and private by design</div></section>
  </main>
}
