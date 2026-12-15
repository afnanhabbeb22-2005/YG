import { useQuery } from '@tanstack/react-query'
import { Activity, ArrowDownRight, ArrowRight, CheckCircle2, Clock3, FileText, FolderKanban, Plus, TriangleAlert } from 'lucide-react'
import { Link } from 'react-router-dom'
import { api } from '../services/api'
import { useProjectScope } from '../layouts/AppLayout'
import { useAuth } from '../auth/AuthProvider'
import { EmptyState, ErrorState, LoadingBlock, PageHeading, StatusPill } from '../components/Primitives'

export function DashboardPage() {
  const { project, projects, canProject, setProjectId } = useProjectScope()
  const { isAdmin } = useAuth()
  const summary = useQuery({ queryKey: ['summary', project?.id], queryFn: () => api.summary(project!.id), enabled: !!project })
  const docs = useQuery({ queryKey: ['documents', project?.id], queryFn: () => api.documents(project!.id), enabled: !!project })
  const recent = [...(docs.data ?? [])].sort((a, b) => b.created_at.localeCompare(a.created_at)).slice(0, 5)
  const recordCounts = summary.data?.records_by_review_status ?? {}
  const pending = (recordCounts.machine_draft ?? 0) + (recordCounts.in_review ?? 0) + (recordCounts.submitted ?? 0)
  const runningJobs = Object.entries(summary.data?.jobs_by_type_and_status ?? {}).filter(([key]) => /:(queued|running|cancel_requested)$/.test(key)).reduce((sum, [, count]) => sum + count, 0)

  return <>
    <PageHeading eyebrow="Archive intelligence / overview" title="Your archive at a glance." description={project ? `A current view of ${project.name}.` : 'A considered view across your archive workspace.'}
      action={isAdmin && <Link className="button button-primary" to="/projects"><Plus size={16} />New project</Link>} />
    {summary.isLoading ? <LoadingBlock rows={2} /> : summary.isError ? <ErrorState error={summary.error} onRetry={() => void summary.refetch()} /> : null}
    {!project ? <EmptyState title={projects.length ? 'Choose a project' : 'No project access yet'}>
      {projects.length ? 'Select a project from the header to see its work.' : 'An administrator must assign you to a project before its records appear.'}
      {isAdmin && <Link to="/projects" className="button button-secondary">View projects<ArrowRight size={15} /></Link>}
    </EmptyState> : summary.data && <>
      <section className="metric-grid" aria-label="Project statistics">
        <Metric label="Documents" value={summary.data.document_count} note="In this project" icon={<FileText size={18} />} tone="navy" />
        <Metric label="In process" value={runningJobs} note="Queued or running jobs" icon={<Activity size={18} />} tone="teal" />
        <Metric label="Pending review" value={pending} note="Records awaiting a decision" icon={<Clock3 size={18} />} tone="amber" />
        <Metric label="Approved records" value={recordCounts.approved ?? 0} note="Human verified" icon={<CheckCircle2 size={18} />} tone="green" />
        <Metric label="Failed jobs" value={summary.data.failed_jobs} note="Review job details" icon={<TriangleAlert size={18} />} tone={summary.data.failed_jobs ? 'red' : 'muted'} />
      </section>
      <div className="dashboard-columns">
        <section className="surface recent-surface">
          <div className="section-heading"><div><span className="eyebrow">Latest additions</span><h2>Recent documents</h2></div>
            {canProject('document.read') && <Link className="text-link" to={`/projects/${project.id}/documents`}>View library<ArrowRight size={15} /></Link>}</div>
          {docs.isLoading ? <LoadingBlock rows={4} /> : docs.isError ? <ErrorState error={docs.error} onRetry={() => void docs.refetch()} />
            : recent.length === 0 ? <EmptyState title="Your document library is quiet" action={canProject('document.upload') && <Link className="button button-secondary" to={`/projects/${project.id}/documents`}>Add documents</Link>} />
              : <div className="recent-list">{recent.map((doc) => <Link className="recent-row" to={`/documents/${doc.id}`} key={doc.id}>
                <span className="file-glyph"><FileText size={18} /></span><span className="recent-main"><b>{doc.original_filename}</b><small>{doc.total_pages || 'Not rendered'} pages · {new Date(doc.created_at).toLocaleDateString()}</small></span>
                <StatusPill status={doc.status} /><ArrowRight size={15} className="row-arrow" /></Link>)}</div>}
        </section>
        <section className="surface project-surface"><div className="section-heading"><div><span className="eyebrow">Your portfolio</span><h2>Projects</h2></div><FolderKanban size={19} className="quiet-icon" /></div>
          {projects.length === 0 ? <EmptyState title="No assigned projects" /> : <div className="project-mini-list">{projects.slice(0, 5).map((item) => <button key={item.id} className={`project-mini ${item.id === project.id ? 'project-mini-active' : ''}`} onClick={() => setProjectId(item.id)}>
            <span className="project-mini-mark">{item.name.slice(0, 1).toUpperCase()}</span><span><b>{item.name}</b><small>{item.languages.join(' · ') || 'Language not set'}</small></span><ArrowDownRight size={15} /></button>)}</div>}
          {isAdmin && <Link to="/projects" className="button button-secondary button-block"><Plus size={15} />Manage projects</Link>}
        </section>
      </div>
    </>}
  </>
}

function Metric({ label, value, note, icon, tone }: { label: string; value: number; note: string; icon: React.ReactNode; tone: string }) {
  return <article className="metric-card"><div className={`metric-icon metric-${tone}`}>{icon}</div><span className="metric-label">{label}</span>
    <strong>{value.toLocaleString()}</strong><small>{note}</small></article>
}
