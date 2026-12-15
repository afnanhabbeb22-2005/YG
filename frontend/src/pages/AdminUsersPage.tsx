import { FormEvent, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { UserPlus, Users } from 'lucide-react'
import { Navigate } from 'react-router-dom'
import { api } from '../services/api'
import { useAuth } from '../auth/AuthProvider'
import { EmptyState, ErrorState, LoadingBlock, PageHeading, StatusPill } from '../components/Primitives'
import { useToast } from '../components/Toast'

export function AdminUsersPage() {
  const { isAdmin } = useAuth(); const notify = useToast(); const client = useQueryClient()
  const users = useQuery({ queryKey: ['users'], queryFn: api.users, enabled: isAdmin })
  const [creating, setCreating] = useState(false); const [email, setEmail] = useState(''); const [password, setPassword] = useState('')
  const create = useMutation({ mutationFn: () => api.createUser(email.trim(), password), onSuccess: async () => {
    await client.invalidateQueries({ queryKey: ['users'] }); setCreating(false); setEmail(''); setPassword(''); notify('Account created inactive. Activate it and assign project access.', 'success')
  }, onError: (error) => notify(error.message, 'error') })
  const activate = useMutation({ mutationFn: ({ id, is_active }: { id: string; is_active: boolean }) => api.activateUser(id, is_active),
    onSuccess: () => client.invalidateQueries({ queryKey: ['users'] }), onError: (error) => notify(error.message, 'error') })
  if (!isAdmin) return <Navigate to="/dashboard" replace />
  const submit = (event: FormEvent) => { event.preventDefault(); create.mutate() }
  return <>
    <PageHeading eyebrow="Administration / accounts" title="Access management" description="Provision accounts and activate access. Project membership is assigned separately inside each project."
      action={<button className="button button-primary" onClick={() => setCreating((value) => !value)}><UserPlus size={16} />{creating ? 'Close form' : 'Create account'}</button>} />
    <div className="callout-info"><Users size={17} /><span>New accounts are inactive by default. Activate an account, then add it to one or more projects with the appropriate role.</span></div>
    {creating && <form className="surface create-user-form" onSubmit={submit}>
      <label className="field-label">Institution email<input required type="email" value={email} onChange={(event) => setEmail(event.target.value)} /></label>
      <label className="field-label">Temporary password <span className="field-hint">At least 12 characters. Share securely with the user.</span><input required type="password" minLength={12} autoComplete="new-password" value={password} onChange={(event) => setPassword(event.target.value)} /></label>
      <button className="button button-primary" disabled={create.isPending}>{create.isPending ? 'Creating…' : 'Create inactive account'}</button>
    </form>}
    {users.isLoading ? <LoadingBlock rows={5} /> : users.isError ? <ErrorState error={users.error} onRetry={() => void users.refetch()} />
      : users.data?.length ? <div className="table-wrap"><table className="data-table"><thead><tr><th>Account</th><th>Global role</th><th>Created</th><th>Status</th><th>Access</th></tr></thead>
        <tbody>{users.data.map((user) => <tr key={user.id}><td><span className="user-cell"><span className="avatar avatar-muted">{user.email.slice(0, 1).toUpperCase()}</span>{user.email}</span></td>
          <td>{user.global_role}</td><td>{new Date(user.created_at).toLocaleDateString()}</td><td><StatusPill status={user.is_active ? 'active' : 'inactive'} /></td>
          <td><button className={`button button-small ${user.is_active ? 'button-quiet' : 'button-secondary'}`} disabled={activate.isPending}
            onClick={() => activate.mutate({ id: user.id, is_active: !user.is_active })}>{user.is_active ? 'Deactivate' : 'Activate'}</button></td></tr>)}</tbody></table></div>
        : <EmptyState title="No accounts created" />}
  </>
}
