import { DragEvent, ChangeEvent, useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, FilePlus2, FileText, FolderOpen, Search, UploadCloud, WandSparkles } from 'lucide-react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api } from '../services/api'
import { useAuth } from '../auth/AuthProvider'
import { useProjectScope } from '../layouts/AppLayout'
import { EmptyState, ErrorState, LoadingBlock, PageHeading, StatusPill } from '../components/Primitives'
import { useToast } from '../components/Toast'
import type { BulkBatch, DocumentItem } from '../types/api'

const ALLOWED = new Set(['pdf', 'jpg', 'jpeg', 'png', 'tif', 'tiff', 'webp'])
const MAX_BYTES = 100 * 1024 * 1024

export function DocumentsPage() {
  const { projectId = '' } = useParams<{ projectId: string }>()
  const { project, setProjectId, canProject } = useProjectScope()
  const { isAdmin } = useAuth(); const notify = useToast(); const queryClient = useQueryClient(); const navigate = useNavigate()
  const fileInput = useRef<HTMLInputElement>(null)
  const folderInput = useRef<HTMLInputElement>(null)
  const [search, setSearch] = useState(''); const [status, setStatus] = useState('all')
  const [dragging, setDragging] = useState(false)
  const [bulkBatch, setBulkBatch] = useState<BulkBatch | null>(null)
  const [bulkTemplateId, setBulkTemplateId] = useState('')
  const [allowDuplicates, setAllowDuplicates] = useState(false)
  const [bulkStatuses, setBulkStatuses] = useState<Array<{ name: string; status: 'queued' | 'uploading' | 'complete' | 'duplicate' | 'failed'; progress: number; error?: string }>>([])
  const [language, setLanguage] = useState<'fr' | 'es' | 'it'>((project?.languages[0] as 'fr' | 'es' | 'it') || 'fr')
  const [textMode, setTextMode] = useState<'printed' | 'handwritten'>('printed')
  const [quality, setQuality] = useState<'clear' | 'degraded'>('clear')
  const query = useQuery({ queryKey: ['documents', projectId], queryFn: () => api.documents(projectId), enabled: !!projectId })
  const templates = useQuery({ queryKey: ['templates', projectId], queryFn: () => api.templates(projectId), enabled: !!projectId })
  useEffect(() => { if (projectId && project?.id !== projectId) setProjectId(projectId) }, [projectId, project?.id])
  useEffect(() => { const supported = project?.languages.find((item) => ['fr', 'es', 'it'].includes(item)) as 'fr' | 'es' | 'it' | undefined; if (supported) setLanguage(supported) }, [project?.id])
  useEffect(() => {
    if (folderInput.current) folderInput.current.setAttribute('webkitdirectory', '')
  }, [])

  const bulkHistory = useQuery({
    queryKey: ['bulk-batches', projectId],
    queryFn: () => api.bulkBatches(projectId),
    enabled: !!projectId,
  })
  const activeBatchQuery = useQuery({
    queryKey: ['bulk-batch', bulkBatch?.batch_id],
    queryFn: () => api.bulkBatch(bulkBatch!.batch_id),
    enabled: !!bulkBatch?.batch_id,
    refetchInterval: bulkBatch && ['queued', 'processing', 'running', 'cancel_requested'].includes(bulkBatch.status) ? 2000 : false,
  })
  useEffect(() => {
    if (activeBatchQuery.data) setBulkBatch(activeBatchQuery.data)
  }, [activeBatchQuery.data])
  const monitorQuery = useQuery({
    queryKey: ['bulk-monitor', bulkBatch?.batch_id],
    queryFn: () => api.bulkMonitor(bulkBatch!.batch_id),
    enabled: !!bulkBatch?.batch_id,
    refetchInterval: bulkBatch && ['queued', 'processing', 'running', 'cancel_requested'].includes(bulkBatch.status) ? 3000 : false,
  })

  const uploadFiles = async (files: File[]) => {
    const preview = files.slice(0, 2000)
    if (preview.length !== files.length) notify('Only the first 2,000 files can be added to one batch.', 'error')
    const valid = preview.filter((file) => ALLOWED.has(file.name.split('.').pop()?.toLowerCase() ?? '') && file.size <= MAX_BYTES)
    const invalidCount = preview.length - valid.length
    if (invalidCount) notify(`${invalidCount} file${invalidCount === 1 ? '' : 's'} failed format or size validation.`, 'error')
    if (!valid.length) return
    const template = bulkTemplateId || undefined
    const batch = await api.createBulkBatch(projectId, {
      expected_file_count: valid.length,
      expected_total_size: valid.reduce((sum, file) => sum + file.size, 0),
      extraction_template_id: template ?? null,
      recognition_config: { language, text_mode: textMode, quality, batch_size: 1 },
    })
    setBulkBatch(batch)
    setBulkStatuses(valid.slice(0, 20).map((file) => ({ name: file.name, status: 'queued', progress: 0 })))
    let next = 0
    const workers = Array.from({ length: Math.min(3, valid.length) }, async () => {
      while (next < valid.length) {
        const index = next++
        const file = valid[index]
        setBulkStatuses((current) => current.map((item, i) => i === index ? { ...item, status: 'uploading' as const } : item).slice(0, 20))
        try {
          const result = await api.uploadBulkFile(batch.batch_id, index, file,
            allowDuplicates ? 'allow_duplicate' : 'record_duplicate',
            (progress) => setBulkStatuses((current) => current.map((item, i) => i === index ? { ...item, progress } : item).slice(0, 20)))
          setBulkStatuses((current) => current.map((item, i) => i === index
            ? { ...item, status: (result.status === 'duplicate' ? 'duplicate' : 'complete') as 'duplicate' | 'complete', progress: 1 }
            : item).slice(0, 20))
        } catch (error) {
          setBulkStatuses((current) => current.map((item, i) => i === index
            ? { ...item, status: 'failed' as const, error: error instanceof Error ? error.message : 'Upload failed.' }
            : item).slice(0, 20))
        }
      }
    })
    await Promise.all(workers)
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['documents', projectId] }),
      queryClient.invalidateQueries({ queryKey: ['bulk-batches', projectId] }),
    ])
  }
  const onInput = (event: ChangeEvent<HTMLInputElement>) => { if (event.target.files) void uploadFiles(Array.from(event.target.files)); event.target.value = '' }
  const onDrop = (event: DragEvent) => { event.preventDefault(); setDragging(false); void uploadFiles(Array.from(event.dataTransfer.files)) }

  const recognize = useMutation({ mutationFn: (documentId: string) => api.recognize(documentId, { language, text_mode: textMode, quality, batch_size: 1 }),
    onSuccess: (job) => { addRecentJob(job.job_id); navigate(`/processing?job=${encodeURIComponent(job.job_id)}`) }, onError: (error) => notify(error.message, 'error') })
  const render = useMutation({ mutationFn: api.renderDocument, onSuccess: async (response) => {
    notify(`Rendered ${response.total_pages} page${response.total_pages === 1 ? '' : 's'}.`, 'success')
    await queryClient.invalidateQueries({ queryKey: ['documents', projectId] }); await queryClient.invalidateQueries({ queryKey: ['pages', response.document_id] })
  }, onError: (error) => notify(error.message, 'error') })
  const extract = useMutation({ mutationFn: ({ documentId, templateId }: { documentId: string; templateId: string }) => api.queueExtraction(documentId, templateId),
    onSuccess: (job) => { addRecentJob(job.job_id); navigate(`/processing?job=${encodeURIComponent(job.job_id)}`) }, onError: (error) => notify(error.message, 'error') })

  const filtered = (query.data ?? []).filter((doc) => {
    const matchesSearch = `${doc.original_filename} ${doc.file_type} ${doc.detected_language ?? ''}`.toLowerCase().includes(search.toLowerCase())
    return matchesSearch && (status === 'all' || doc.status === status)
  })
  const approvedTemplates = (templates.data ?? []).filter((template) => template.is_approved)
  const canUpload = canProject('document.upload') || isAdmin

  return <>
    <PageHeading eyebrow="Project workspace / documents" title="Document library" description={project?.name ?? 'Your historical sources, organized and ready for review.'}
      action={<span className="document-count"><FileText size={16} />{query.data?.length ?? 0} sources</span>} />
    {canUpload && <div className={`dropzone ${dragging ? 'dropzone-active' : ''}`} onDragOver={(event) => { event.preventDefault(); setDragging(true) }}
      onDragLeave={() => setDragging(false)} onDrop={onDrop}>
      <input ref={fileInput} type="file" multiple accept=".pdf,.jpg,.jpeg,.png,.tif,.tiff,.webp" onChange={onInput} hidden />
      <input ref={folderInput} type="file" multiple accept=".pdf,.jpg,.jpeg,.png,.tif,.tiff,.webp" onChange={onInput} hidden />
      <span className="dropzone-icon"><UploadCloud size={22} /></span><div className="dropzone-copy"><b>Bring documents into the archive</b><span>PDF, JPEG, PNG, TIFF or WebP · up to 100 MB each</span></div>
      <div className="row-actions"><button className="button button-secondary" onClick={() => fileInput.current?.click()}><FilePlus2 size={16} />Choose files</button><button className="button button-quiet" onClick={() => folderInput.current?.click()}><FolderOpen size={16} />Choose folder</button></div>
    </div>}
    {canUpload && <section className="surface bulk-workflow">
      <div className="bulk-workflow-head"><div><span className="eyebrow">Persistent bulk ingestion</span><h3>Batch processing</h3></div>
        <label className="field-label">Approved extraction template
          <select value={bulkTemplateId} onChange={(event) => setBulkTemplateId(event.target.value)}><option value="">Choose before upload</option>{approvedTemplates.map((template) => <option key={template.id} value={template.id}>{template.name} · v{template.version}</option>)}</select>
        </label></div>
      <label className="bulk-option"><input type="checkbox" checked={allowDuplicates} onChange={(event) => setAllowDuplicates(event.target.checked)} /> Preserve duplicate documents as separate records</label>
      {bulkBatch && <div className="bulk-progress-card">
        <div><b>{bulkBatch.status}</b><span>{bulkBatch.uploaded_count}/{bulkBatch.expected_file_count || bulkBatch.uploaded_count} uploaded · {bulkBatch.duplicate_count} duplicates · {bulkBatch.processed_count} processed</span></div>
        <div className="upload-progress full-progress"><i style={{ width: `${bulkBatch.progress}%` }} /></div>
        {bulkBatch.error_message && <em>{bulkBatch.error_message}</em>}
        <div className="row-actions">
          <button className="button button-primary button-small" disabled={!bulkTemplateId || !['uploading', 'failed', 'completed'].includes(bulkBatch.status) || bulkBatch.uploaded_count === 0} onClick={async () => { try { setBulkBatch(await api.startBulkBatch(bulkBatch.batch_id)); await queryClient.invalidateQueries({ queryKey: ['bulk-batches', projectId] }) } catch (error) { notify(error instanceof Error ? error.message : 'Could not start batch', 'error') } }}>Start processing</button>
          <button className="button button-secondary button-small" disabled={['completed', 'cancelled'].includes(bulkBatch.status)} onClick={async () => setBulkBatch(await api.cancelBulkBatch(bulkBatch.batch_id))}>Cancel batch</button>
          <button className="button button-quiet button-small" disabled={!['failed', 'cancelled'].includes(bulkBatch.status)} onClick={async () => setBulkBatch(await api.retryBulkBatch(bulkBatch.batch_id))}>Retry failed</button>
        </div>
      </div>}
      {monitorQuery.data && <div className="bulk-monitor">
        <div><b>Completed</b><span>{monitorQuery.data.counts.completed}</span></div>
        <div><b>Processing</b><span>{monitorQuery.data.counts.processing}</span></div>
        <div><b>Queued</b><span>{monitorQuery.data.counts.queued}</span></div>
        <div><b>Failed</b><span>{monitorQuery.data.counts.failed}</span></div>
        <div><b>Duplicates</b><span>{monitorQuery.data.counts.duplicates}</span></div>
        <div><b>CPU</b><span>{monitorQuery.data.resources.cpu_percent === null ? 'Unavailable' : `${monitorQuery.data.resources.cpu_percent.toFixed(1)}%`}</span></div>
        <div><b>RAM</b><span>{monitorQuery.data.resources.ram_percent === null ? 'Unavailable' : `${monitorQuery.data.resources.ram_percent.toFixed(1)}%`}</span></div>
        <div><b>GPU</b><span>{monitorQuery.data.resources.gpu_percent === null ? 'Unavailable' : `${monitorQuery.data.resources.gpu_percent.toFixed(1)}%`}</span></div>
        <div><b>VRAM</b><span>{monitorQuery.data.resources.vram_percent === null ? 'Unavailable' : `${monitorQuery.data.resources.vram_percent.toFixed(1)}%`}</span></div>
        <div><b>Queue depth</b><span>{monitorQuery.data.worker.queue_depth ?? 'Unavailable'}</span></div>
        <div><b>Processed/min</b><span>{monitorQuery.data.performance.documents_per_minute?.toFixed(1) ?? 'Unavailable'}</span></div>
        <div><b>Remaining</b><span>{monitorQuery.data.performance.estimated_remaining_seconds === null ? 'Unavailable' : `${monitorQuery.data.performance.estimated_remaining_seconds}s`}</span></div>
      </div>}
      {bulkStatuses.length > 0 && <div className="upload-queue">{bulkStatuses.slice(0, 20).map((item, index) => <div className="upload-row" key={`${item.name}-${index}`}><FileText size={16} /><span>{item.name}</span><div className="upload-progress"><i style={{ width: `${Math.round(item.progress * 100)}%` }} /></div><small>{item.status === 'uploading' ? `${Math.round(item.progress * 100)}%` : item.status}</small>{item.error && <em>{item.error}</em>}</div>)}</div>}
      {bulkHistory.data?.items.length ? <div className="bulk-history"><span className="eyebrow">Recent batches</span>{bulkHistory.data.items.slice(0, 10).map((item) => <button key={item.batch_id} className="bulk-history-row" onClick={async () => setBulkBatch(await api.bulkBatch(item.batch_id))}><b>{item.status}</b><span>{item.uploaded_count} uploaded · {item.processed_count} processed</span><small>{new Date(item.created_at).toLocaleString()}</small></button>)}</div> : null}
    </section>}
    <section className="processing-controls">
      <div><span className="eyebrow">Recognition settings</span><div className="processing-selects">
        <label className="field-label">Language<select value={language} onChange={(event) => setLanguage(event.target.value as 'fr' | 'es' | 'it')}>
          {(project?.languages.filter((item) => ['fr', 'es', 'it'].includes(item)) ?? ['fr', 'es', 'it']).map((item) => <option key={item} value={item}>{({ fr: 'French', es: 'Spanish', it: 'Italian' } as Record<string, string>)[item]} ({item})</option>)}
        </select></label><label className="field-label">Text type<select value={textMode} onChange={(event) => setTextMode(event.target.value as 'printed' | 'handwritten')}><option value="printed">Printed text</option><option value="handwritten">Handwriting</option></select></label></div></div>
      <div className="recognition-disclaimer"><label className="field-label">Print quality<select value={quality} onChange={(event) => setQuality(event.target.value as 'clear' | 'degraded')}><option value="clear">Clear</option><option value="degraded">Degraded</option></select></label>
        <p>{textMode === 'handwritten' ? 'Handwritten recognition needs an existing page-baseline segmentation file. This interface does not expose one, so handwriting jobs are disabled until secure segmentation upload is available.' : 'Model scores are recognition confidence, not verified accuracy.'}</p></div>
    </section>
    <div className="toolbar document-toolbar"><label className="search-field"><Search size={16} /><input aria-label="Search documents" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search by filename, type or language" /></label>
      <select aria-label="Filter by status" value={status} onChange={(event) => setStatus(event.target.value)}><option value="all">All statuses</option>{[...new Set((query.data ?? []).map((doc) => doc.status))].map((item) => <option key={item}>{item}</option>)}</select>
    </div>
    {query.isLoading ? <LoadingBlock rows={5} /> : query.isError ? <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      : filtered.length === 0 ? <EmptyState title={query.data?.length ? 'No documents match these filters' : 'No documents in this project'}>
        {canUpload ? 'Upload an image or PDF above to begin.' : 'A project manager can upload source documents.'}</EmptyState>
      : <div className="table-wrap"><table className="data-table document-table"><thead><tr><th>Source</th><th>Pages</th><th>Language</th><th>Added</th><th>Status</th><th className="actions-col">Actions</th></tr></thead>
        <tbody>{filtered.map((doc) => <DocumentRow key={doc.id} doc={doc} canProcess={canProject('recognition.run') || isAdmin} canExtract={canProject('extraction.run') || isAdmin} canUpload={canUpload}
          approvedTemplates={approvedTemplates} textMode={textMode} onRender={() => render.mutate(doc.id)} onRecognize={() => recognize.mutate(doc.id)}
          onExtract={(templateId) => extract.mutate({ documentId: doc.id, templateId })} busy={render.isPending || recognize.isPending || extract.isPending} />)}</tbody></table></div>}
  </>
}

function DocumentRow({ doc, canProcess, canExtract, canUpload, approvedTemplates, textMode, onRender, onRecognize, onExtract, busy }: {
  doc: DocumentItem; canProcess: boolean; canExtract: boolean; canUpload: boolean; approvedTemplates: { id: string; name: string }[]; textMode: 'printed' | 'handwritten'
  onRender: () => void; onRecognize: () => void; onExtract: (id: string) => void; busy: boolean
}) {
  const [templateId, setTemplateId] = useState('')
  return <tr><td><Link to={`/documents/${doc.id}`} className="document-name-cell"><span className="file-glyph"><FileText size={18} /></span><span><b>{doc.original_filename}</b><small>{doc.file_type.toUpperCase()} · {formatBytes(doc.file_size)}</small></span></Link></td>
    <td>{doc.total_pages || <span className="muted">—</span>}</td><td>{doc.detected_language?.toUpperCase() ?? <span className="muted">Not detected</span>}</td>
    <td>{new Date(doc.created_at).toLocaleDateString()}</td><td><StatusPill status={doc.status} /></td>
    <td><div className="row-actions"><Link className="icon-button" to={`/documents/${doc.id}`} title="Inspect document" aria-label="Inspect document"><ArrowRight size={16} /></Link>
      {canProcess && <>
        {doc.total_pages === 0 ? <button className="button button-small button-quiet" disabled={busy} onClick={onRender}><FolderOpen size={14} />Render</button>
          : <button className="button button-small button-secondary" disabled={busy || textMode === 'handwritten'} title={textMode === 'handwritten' ? 'Baseline segmentation is not configured' : undefined} onClick={onRecognize}><WandSparkles size={14} />Recognize</button>}
        {canExtract && doc.status === 'recognized' && approvedTemplates.length > 0 && <select aria-label={`Extraction template for ${doc.original_filename}`} value={templateId} onChange={(event) => setTemplateId(event.target.value)}>
          <option value="">Template…</option>{approvedTemplates.map((template) => <option key={template.id} value={template.id}>{template.name}</option>)}</select>}
        {canExtract && doc.status === 'recognized' && templateId && <button className="button button-small button-quiet" disabled={busy} onClick={() => onExtract(templateId)}>Extract</button>}
      </>}{canUpload && doc.total_pages > 0 && <button className="button button-small button-quiet" title="Render already available pages" onClick={onRender}>Pages</button>}</div></td>
  </tr>
}
function formatBytes(value: number) { return value < 1024 * 1024 ? `${Math.ceil(value / 1024)} KB` : `${(value / (1024 * 1024)).toFixed(1)} MB` }
export function addRecentJob(id: string) {
  const key = 'archive.recentJobs'; const current = JSON.parse(localStorage.getItem(key) ?? '[]') as string[]
  localStorage.setItem(key, JSON.stringify([id, ...current.filter((value) => value !== id)].slice(0, 20)))
}
