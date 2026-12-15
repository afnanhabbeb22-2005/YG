import { createContext, useContext, useEffect, useMemo, useState } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api, ApiError, setCsrfToken } from '../services/api'
import type { MeResponse } from '../types/api'

interface AuthValue {
  me: MeResponse | undefined
  isLoading: boolean
  error: Error | null
  login: (email: string, password: string) => Promise<void>
  logout: () => Promise<void>
  can: (permission: string) => boolean
  isAdmin: boolean
}
const AuthContext = createContext<AuthValue | null>(null)

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const queryClient = useQueryClient()
  const [expired, setExpired] = useState(false)
  const meQuery = useQuery({
    queryKey: ['auth', 'me'], queryFn: api.me, retry: false,
    refetchInterval: 120_000, refetchOnWindowFocus: true,
  })

  useEffect(() => {
    const onExpired = () => {
      setExpired(true)
      setCsrfToken('')
      queryClient.setQueryData(['auth', 'me'], undefined)
    }
    window.addEventListener('archive:session-expired', onExpired)
    return () => window.removeEventListener('archive:session-expired', onExpired)
  }, [queryClient])

  const login = async (email: string, password: string) => {
    await api.login(email, password)
    setExpired(false)
    await queryClient.invalidateQueries({ queryKey: ['auth', 'me'] })
  }
  const logout = async () => {
    try { await api.logout() }
    finally {
      setExpired(true)
      await queryClient.clear()
    }
  }
  const me = expired ? undefined : meQuery.data
  const value = useMemo<AuthValue>(() => ({
    me, isLoading: meQuery.isLoading, error: meQuery.error as Error | null,
    login, logout, isAdmin: me?.user.global_role === 'administrator',
    can: (permission) => me?.permissions.includes(permission) === true ||
      me?.projects.some((project) => project.permissions.includes(permission)) === true,
  }), [me, meQuery.isLoading, meQuery.error])
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const value = useContext(AuthContext)
  if (!value) throw new Error('useAuth must be used inside AuthProvider')
  return value
}

export function RequireAuth({ children }: { children: React.ReactNode }) {
  const { me, isLoading, error } = useAuth()
  const location = useLocation()
  if (isLoading) return <div className="route-loading" role="status">Opening secure workspace…</div>
  if (me) return children
  if (error && !(error instanceof ApiError && error.status === 401)) {
    return <main className="connection-state"><span className="eyebrow">Connection unavailable</span>
      <h1>We could not reach the archive service.</h1><p>{error.message}</p>
      <button className="button button-primary" onClick={() => window.location.reload()}>Try again</button></main>
  }
  return <Navigate to="/login" state={{ from: location.pathname }} replace />
}
