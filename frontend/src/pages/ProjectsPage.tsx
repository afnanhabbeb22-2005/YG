import { FormEvent, useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, BriefcaseBusiness, Plus, Search, Users } from 'lucide-react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api } from '../services/api'
import { useAuth } from '../auth/AuthProvider'
import { useProjectScope } from '../layouts/AppLayout'
import { EmptyState, ErrorState, LoadingBlock, Modal, PageHeading, StatusPill } from '../components/Primitives'
import { useToast } from '../components/Toast'
import type { Project } from '../types/api'

export function ProjectsPage() {
  const queryClient = useQueryClient(); const notify = useToast(); const navigate = useNavigate()
  const { setProjectId } = useProjectScope(); const { isAdmin } = useAuth()
  const [createOpen, setCreateOpen] = useState(false); const [search, setSearch] = useState('')
  const query = useQuery({ queryKey: ['projects'], queryFn: api.projects })
  const create = useMutation({ mutationFn: api.createProject, onSuccess: async (project) => {
    await queryClient.invalidateQueries({ queryKey: ['projects'] }); setProjectId(project.id); setCreateOpen(false)
    notify('Project created and ready for members.', 'success'); navigate(`/projects/${project.id}`)
  }, onError: (error) => notify(error.message, 'error') })
  const filtered = (query.data ?? []).filter((project) => `${project.name} ${project.client_name ?? ''} ${project.document_type ?? ''}`.toLowerCase().includes(search.toLowerCase()))
  return <>
    <PageHeading eyebrow="Workspace / projects" title="Projects" description="Your assigned archival collections and processing work."
      action={isAdmin && <button className="button button-primary" onClick={() => setCreateOpen(true)}><Plus size={16} />Create project</button>} />
    <div className="toolbar"><label className="search-field"><Search size={16} /><input aria-label="Search projects" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search projects" /></label>
      <span className="toolbar-count">{query.data?.length ?? 0} projects</span></div>
    {query.isLoading ? <LoadingBlock rows={4} /> : query.isError ? <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      : filtered.length === 0 ? <EmptyState title={query.data?.length ? 'No matching projects' : 'No projects assigned'}>
        {isAdmin ? 'Create a project, then assign people from its access panel.' : 'Ask an administrator to add you to an archive project.'}
      </EmptyState> : <div className="project-grid">{filtered.map((project) => <ProjectCard key={project.id} project={project} onOpen={() => { setProjectId(project.id); navigate(`/projects/${project.id}`) }} />)}</div>}
    {createOpen && <CreateProjectModal busy={create.isPending} onClose={() => setCreateOpen(false)} onSubmit={(body) => create.mutate(body)} />}
  </>
}

function ProjectCard({ project, onOpen }: { project: Project; onOpen: () => void }) {
  const summary = useQuery({ queryKey: ['summary', project.id], queryFn: () => api.summary(project.id) })
  return <article className="project-card">
    <div className="project-card-head"><span className="project-card-symbol"><BriefcaseBusiness size={19} /></span><StatusPill status={project.status} /></div>
    <span className="eyebrow">{project.client_name || 'ARCHIVE PROJECT'}</span><h2>{project.name}</h2>
    <p>{project.description || project.document_type || 'Historical documents and structured evidence.'}</p>
    <div className="project-card-stats"><span><b>{summary.data?.document_count ?? '—'}</b><small>documents</small></span>
      <span><b>{Object.entries(summary.data?.records_by_review_status ?? {}).filter(([key]) => ['machine_draft', 'in_review', 'submitted'].includes(key)).reduce((n, [, count]) => n + count, 0) || 0}</b><small>to review</small></span>
      <span><b>{project.languages.length || '—'}</b><small>languages</small></span></div>
    <div className="project-card-foot"><div className="language-tags">{project.languages.slice(0, 3).map((language) => <span key={language}>{language.toUpperCase()}</span>)}</div>
      <button className="icon-button open-arrow" onClick={onOpen} aria-label={`Open ${project.name}`}><ArrowRight size={17} /></button></div>
    {summary.isError && <small className="inline-hint">Project statistics are temporarily unavailable.</small>}
  </article>
}

function CreateProjectModal({ busy, onClose, onSubmit }: { busy: boolean; onClose: () => void; onSubmit: (body: Pick<Project, 'name' | 'languages'> & Partial<Pick<Project, 'description' | 'client_name' | 'document_type'>>) => void }) {
  const [name, setName] = useState(''); const [client, setClient] = useState(''); const [description, setDescription] = useState(''); const [languages, setLanguages] = useState('fr')
  const submit = (event: FormEvent) => { event.preventDefault(); onSubmit({ name: name.trim(), client_name: client.trim() || null,
    description: description.trim() || null, languages: languages.split(',').map((item) => item.trim().toLowerCase()).filter(Boolean) }) }
  return <Modal title="Create a project" onClose={onClose}><form className="stack-form" onSubmit={submit}>
    <label className="field-label">Project name<input required maxLength={255} value={name} onChange={(event) => setName(event.target.value)} /></label>
    <label className="field-label">Archive or client name<input maxLength={255} value={client} onChange={(event) => setClient(event.target.value)} /></label>
    <label className="field-label">Description<textarea rows={3} value={description} onChange={(event) => setDescription(event.target.value)} /></label>
    <label className="field-label">Languages <span className="field-hint">Comma-separated codes: fr, es, it</span><input value={languages} onChange={(event) => setLanguages(event.target.value)} /></label>
    <div className="form-actions"><button type="button" className="button button-quiet" onClick={onClose}>Cancel</button><button className="button button-primary" disabled={busy}>{busy ? 'Creating…' : 'Create project'}</button></div>
  </form></Modal>
}

export function ProjectOverviewPage() {
  const { projectId = '' } = useProjectScopeRoute()
  const { setProjectId } = useProjectScope()
  const { isAdmin } = useAuth()
  const projectQuery = useQuery({ queryKey: ['project', projectId], queryFn: () => api.project(projectId) })
  const summary = useQuery({ queryKey: ['summary', projectId], queryFn: () => api.summary(projectId), enabled: !!projectId })
  useEffect(() => { if (projectId) setProjectId(projectId) }, [projectId])
  if (projectQuery.isLoading) return <LoadingBlock rows={4} />
  if (projectQuery.isError || !projectQuery.data) return <ErrorState error={projectQuery.error} />
  const project = projectQuery.data
  return <>
    <PageHeading eyebrow="Project workspace" title={project.name} description={project.description || `${project.client_name || 'Historical archive'} · ${project.languages.map((x) => x.toUpperCase()).join(' / ') || 'Languages not set'}`} />
    <div className="metric-grid metric-grid-compact"><SmallMetric label="Documents" value={summary.data?.document_count} />
      <SmallMetric label="Failed jobs" value={summary.data?.failed_jobs} /><SmallMetric label="Project status" text={project.status} />
      <SmallMetric label="Created" text={new Date(project.created_at).toLocaleDateString()} /></div>
    <div className="workspace-launch-grid">
      <LaunchTile to={`/projects/${project.id}/documents`} title="Document library" text="Upload, render and inspect source documents." icon="01" />
      <LaunchTile to={`/projects/${project.id}/guidelines`} title="Guideline studio" text="Manage instructions, schemas and approved templates." icon="02" />
      <LaunchTile to={`/projects/${project.id}/records`} title="Record explorer" text="Search extracted records and review status." icon="03" />
    </div>
    {isAdmin && <MembershipManager projectId={project.id} />}
  </>
}

function useProjectScopeRoute() {
  // Keeps route parameters as the source of truth for deep-linked project workspaces.
  return useParams<{ projectId: string }>()
}

function SmallMetric({ label, value, text }: { label: string; value?: number; text?: string }) {
  return <div className="small-metric"><span>{label}</span><b>{value === undefined ? (text ?? '—') : value.toLocaleString()}</b></div>
}
function LaunchTile({ to, title, text, icon }: { to: string; title: string; text: string; icon: string }) {
  return <Link className="launch-tile" to={to}><span className="launch-index">{icon}</span><h2>{title}</h2><p>{text}</p><ArrowRight size={17} /></Link>
}

function MembershipManager({ projectId }: { projectId: string }) {
  const queryClient = useQueryClient(); const notify = useToast()
  const members = useQuery({ queryKey: ['memberships', projectId], queryFn: () => api.memberships(projectId) })
  const users = useQuery({ queryKey: ['users'], queryFn: api.users })
  const [userId, setUserId] = useState(''); const [role, setRole] = useState('reviewer')
  const available = (users.data ?? []).filter((user) => user.is_active && !members.data?.some((member) => member.user_id === user.id))
  const assign = useMutation({ mutationFn: () => api.setMembership(projectId, userId, role), onSuccess: async () => {
    await queryClient.invalidateQueries({ queryKey: ['memberships', projectId] }); await queryClient.invalidateQueries({ queryKey: ['projects'] });
    setUserId(''); notify('Project access updated.', 'success')
  }, onError: (error) => notify(error.message, 'error') })
  const remove = useMutation({ mutationFn: (memberId: string) => api.deleteMembership(projectId, memberId), onSuccess: () => queryClient.invalidateQueries({ queryKey: ['memberships', projectId] }), onError: (error) => notify(error.message, 'error') })
  return <section className="surface membership-panel"><div className="section-heading"><div><span className="eyebrow">Administrator controls</span><h2>Project access</h2></div><Users size={19} className="quiet-icon" /></div>
    <p className="muted">Membership is explicit. Existing project records remain private until access is assigned.</p>
    <div className="membership-add"><label className="field-label">Active user<select value={userId} onChange={(event) => setUserId(event.target.value)}><option value="">Choose a user</option>{available.map((user) => <option value={user.id} key={user.id}>{user.email}</option>)}</select></label>
      <label className="field-label">Role<select value={role} onChange={(event) => setRole(event.target.value)}><option value="project_manager">Project manager</option><option value="reviewer">Reviewer</option><option value="viewer">Viewer</option></select></label>
      <button className="button button-primary" disabled={!userId || assign.isPending} onClick={() => assign.mutate()}><Plus size={15} />Assign access</button></div>
    {members.isLoading ? <LoadingBlock rows={2} /> : members.isError ? <ErrorState error={members.error} onRetry={() => void members.refetch()} />
      : members.data?.length ? <div className="membership-list">{members.data.map((member) => <div className="membership-row" key={member.user_id}>
        <span className="avatar avatar-muted">{member.email.slice(0, 1).toUpperCase()}</span><span className="member-email">{member.email}<small>{member.is_active ? 'Active account' : 'Inactive account'}</small></span>
        <select aria-label={`Role for ${member.email}`} value={member.role} onChange={(event) => void api.setMembership(projectId, member.user_id, event.target.value).then(() => queryClient.invalidateQueries({ queryKey: ['memberships', projectId] })).catch((error: Error) => notify(error.message, 'error'))}>
          <option value="project_manager">Project manager</option><option value="reviewer">Reviewer</option><option value="viewer">Viewer</option></select>
        <button className="button button-quiet button-small" onClick={() => { if (window.confirm(`Remove ${member.email} from this project?`)) remove.mutate(member.user_id) }}>Remove</button>
      </div>)}</div> : <EmptyState title="No project members yet" />}
  </section>
}
