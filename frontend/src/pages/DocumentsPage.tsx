import { DragEvent, ChangeEvent, useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, FilePlus2, FileText, FolderOpen, Search, UploadCloud, WandSparkles } from 'lucide-react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api } from '../services/api'
import { useAuth } from '../auth/AuthProvider'
import { useProjectScope } from '../layouts/AppLayout'
import { EmptyState, ErrorState, LoadingBlock, PageHeading, StatusPill } from '../components/Primitives'
import { useToast } from '../components/Toast'
import type { DocumentItem } from '../types/api'

const ALLOWED = new Set(['pdf', 'jpg', 'jpeg', 'png', 'tif', 'tiff', 'webp'])
const MAX_BYTES = 100 * 1024 * 1024
type UploadItem = { id: string; file: File; progress: number; status: 'queued' | 'uploading' | 'complete' | 'failed'; error?: string; documentId?: string }

export function DocumentsPage() {
  const { projectId = '' } = useParams<{ projectId: string }>()
  const { project, setProjectId, canProject } = useProjectScope()
  const { isAdmin } = useAuth(); const notify = useToast(); const queryClient = useQueryClient(); const navigate = useNavigate()
  const fileInput = useRef<HTMLInputElement>(null)
  const [uploads, setUploads] = useState<UploadItem[]>([])
  const [search, setSearch] = useState(''); const [status, setStatus] = useState('all')
  const [dragging, setDragging] = useState(false)
  const [language, setLanguage] = useState<'fr' | 'es' | 'it'>((project?.languages[0] as 'fr' | 'es' | 'it') || 'fr')
  const [textMode, setTextMode] = useState<'printed' | 'handwritten'>('printed')
  const [quality, setQuality] = useState<'clear' | 'degraded'>('clear')
  const query = useQuery({ queryKey: ['documents', projectId], queryFn: () => api.documents(projectId), enabled: !!projectId })
  const templates = useQuery({ queryKey: ['templates', projectId], queryFn: () => api.templates(projectId), enabled: !!projectId })
  useEffect(() => { if (projectId && project?.id !== projectId) setProjectId(projectId) }, [projectId, project?.id])
  useEffect(() => { const supported = project?.languages.find((item) => ['fr', 'es', 'it'].includes(item)) as 'fr' | 'es' | 'it' | undefined; if (supported) setLanguage(supported) }, [project?.id])

  const uploadFiles = async (files: File[]) => {
    const batch = files.map((file) => ({ id: crypto.randomUUID(), file, progress: 0,
      status: ALLOWED.has(file.name.split('.').pop()?.toLowerCase() ?? '') && file.size <= MAX_BYTES ? 'queued' as const : 'failed' as const,
      error: !ALLOWED.has(file.name.split('.').pop()?.toLowerCase() ?? '') ? 'Use PDF, JPEG, PNG, TIFF or WebP.' : file.size > MAX_BYTES ? 'File exceeds the 100 MB upload limit.' : undefined }))
    setUploads((current) => [...batch, ...current].slice(0, 20))
    for (const item of batch) {
      if (item.status === 'failed') continue
      setUploads((current) => current.map((entry) => entry.id === item.id ? { ...entry, status: 'uploading' } : entry))
      try {
        const response = await api.uploadDocument(projectId, item.file, (progress) => setUploads((current) => current.map((entry) => entry.id === item.id ? { ...entry, progress } : entry)))
        setUploads((current) => current.map((entry) => entry.id === item.id ? { ...entry, status: 'complete', progress: 1, documentId: response.id } : entry))
      } catch (error) {
        setUploads((current) => current.map((entry) => entry.id === item.id ? { ...entry, status: 'failed', error: error instanceof Error ? error.message : 'Upload failed.' } : entry))
      }
    }
    await queryClient.invalidateQueries({ queryKey: ['documents', projectId] })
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
      <span className="dropzone-icon"><UploadCloud size={22} /></span><div className="dropzone-copy"><b>Bring documents into the archive</b><span>PDF, JPEG, PNG, TIFF or WebP · up to 100 MB each</span></div>
      <button className="button button-secondary" onClick={() => fileInput.current?.click()}><FilePlus2 size={16} />Choose files</button>
    </div>}
    {uploads.length > 0 && <div className="upload-queue" aria-live="polite">{uploads.map((item) => <div className="upload-row" key={item.id}>
      <FileText size={16} /><span>{item.file.name}</span><div className="upload-progress"><i style={{ width: `${Math.round(item.progress * 100)}%` }} /></div>
      <small>{item.status === 'uploading' ? `${Math.round(item.progress * 100)}%` : item.status}</small>{item.error && <em>{item.error}</em>}
    </div>)}</div>}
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
