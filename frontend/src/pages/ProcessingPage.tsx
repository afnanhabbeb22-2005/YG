import { useQuery } from '@tanstack/react-query'
import { Activity, ArrowRight, CircleHelp, Pause, RefreshCw, Workflow } from 'lucide-react'
import { Link, useSearchParams } from 'react-router-dom'
import { api } from '../services/api'
import { useProjectScope } from '../layouts/AppLayout'
import { useAuth } from '../auth/AuthProvider'
import { ErrorState, LoadingBlock, PageHeading, StatusPill } from '../components/Primitives'
import { useToast } from '../components/Toast'

const KEY = 'archive.recentJobs'
function readIds(): string[] { try { const parsed: unknown = JSON.parse(localStorage.getItem(KEY) ?? '[]'); return Array.isArray(parsed) ? parsed.filter((item): item is string => typeof item === 'string').slice(0, 20) : [] } catch { return [] } }

export function ProcessingPage() {
  const [params] = useSearchParams(); const targetId = params.get('job')
  const ids = readIds()
  if (targetId && !ids.includes(targetId)) ids.unshift(targetId)
  const uniqueIds = [...new Set(ids)].slice(0, 20)
  const { project } = useProjectScope()
  return <>
    <PageHeading eyebrow="Work queue / status" title="Processing center" description="Live status is read from persisted PostgreSQL job records. This device keeps the recent job references." />
    {targetId && <JobStatus jobId={targetId} expanded />}
    {uniqueIds.length ? <div className="jobs-list">{uniqueIds.map((id) => <JobStatus key={id} jobId={id} expanded={id === targetId} />)}</div>
      : <div className="surface processing-empty"><Workflow size={26} /><h2>No recent jobs on this device</h2><p>Start recognition or extraction from a rendered document to see live progress here.</p>
        {project && <Link className="button button-secondary" to={`/projects/${project.id}/documents`}>Open document library<ArrowRight size={15} /></Link>}</div>}
    <p className="page-footnote"><CircleHelp size={14} />The backend exposes status per job, not a global job-list endpoint; this page does not imply a complete server-side queue.</p>
  </>
}

function JobStatus({ jobId, expanded }: { jobId: string; expanded: boolean }) {
  const { me, isAdmin } = useAuth(); const notify = useToast()
  const query = useQuery({ queryKey: ['job', jobId], queryFn: () => api.job(jobId), refetchInterval: (state) => {
    const status = state.state.data?.status
    return status && ['completed', 'failed', 'cancelled'].includes(status) ? false : 2500
  }, retry: false })
  const job = query.data
  const documentQuery = useQuery({ queryKey: ['document', job?.document_id], queryFn: () => api.document(job!.document_id!), enabled: !!job?.document_id, retry: false })
  const access = me?.projects.find((item) => item.project_id === documentQuery.data?.project_id)
  const canOperate = isAdmin || access?.permissions.includes('recognition.run') === true || access?.permissions.includes('extraction.run') === true
  const refetch = () => void query.refetch()

  const action = async (kind: 'resume' | 'cancel') => {
    try {
      if (kind === 'cancel') await api.cancelJob(jobId)
      else await api.resumeJob(jobId)
      await query.refetch()
      notify(kind === 'cancel' ? 'Cancellation requested.' : 'Job resume requested.', 'success')
    } catch (error) { notify(error instanceof Error ? error.message : 'Job action failed.', 'error') }
  }

  if (query.isLoading) return <article className="job-card"><LoadingBlock rows={2} /></article>
  if (query.isError || !job) return <article className="job-card job-unavailable"><ErrorState error={query.error} onRetry={refetch} /><small>Job reference {jobId.slice(0, 8)}…</small></article>
  const active = ['queued', 'running', 'cancel_requested'].includes(job.status)
  const progress = Math.min(100, Math.max(0, job.progress ?? 0))
  return <article className={`job-card ${expanded ? 'job-card-expanded' : ''}`}>
    <div className="job-card-top"><span className="job-icon"><Activity size={18} /></span><div className="job-title"><b>{job.current_stage?.replaceAll('_', ' ') || 'Document processing'}</b>
      <small>{documentQuery.data?.original_filename ?? `Document ${job.document_id?.slice(0, 8)}`} · queued {job.created_at ? new Date(job.created_at).toLocaleString() : 'time unavailable'}</small></div>
      <StatusPill status={job.status} /></div>
    <div className="job-progress-label"><span>{active ? 'Reported progress' : job.status === 'completed' ? 'Processing complete' : 'Processing ended'}</span><b>{progress}%</b></div>
    <div className="progress-track" role="progressbar" aria-valuenow={progress} aria-valuemin={0} aria-valuemax={100}><i style={{ width: `${progress}%` }} /></div>
    {job.error_message && <div className="job-error" role="alert">{job.error_message}</div>}
    <div className="job-card-bottom"><span>{job.result_count ?? 0} persisted results {job.completed_at ? `· finished ${new Date(job.completed_at).toLocaleString()}` : ''}</span>
      <div className="row-actions">{job.document_id && documentQuery.data && <Link className="text-link" to={`/documents/${job.document_id}`}>Open document<ArrowRight size={14} /></Link>}
        {canOperate && job.status === 'failed' && <button className="button button-small button-secondary" onClick={() => void action('resume')}><RefreshCw size={14} />Resume</button>}
        {canOperate && ['queued', 'running'].includes(job.status) && <button className="button button-small button-quiet" onClick={() => void action('cancel')}><Pause size={14} />Cancel</button>}
      </div></div>
  </article>
}
