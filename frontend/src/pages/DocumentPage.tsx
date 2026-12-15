import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, FileText, RefreshCw, WandSparkles } from 'lucide-react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api } from '../services/api'
import { useProjectScope } from '../layouts/AppLayout'
import { useAuth } from '../auth/AuthProvider'
import { DocumentViewer } from '../components/DocumentViewer'
import { EmptyState, ErrorState, LoadingBlock, PageHeading, StatusPill } from '../components/Primitives'
import { useToast } from '../components/Toast'
import { addRecentJob } from './DocumentsPage'

export function DocumentPage() {
  const { documentId = '' } = useParams<{ documentId: string }>()
  const { setProjectId } = useProjectScope(); const { me, isAdmin } = useAuth()
  const queryClient = useQueryClient(); const notify = useToast(); const navigate = useNavigate()
  const [language, setLanguage] = useState<'fr' | 'es' | 'it'>('fr')
  const [textMode, setTextMode] = useState<'printed' | 'handwritten'>('printed')
  const [quality, setQuality] = useState<'clear' | 'degraded'>('clear')
  const [preprocessingProfile, setPreprocessingProfile] = useState<'' | 'clean_print' | 'degraded_print' | 'historical_handwritten' | 'low_contrast' | 'uneven_illumination' | 'structured_register'>('')
  const [templateId, setTemplateId] = useState('')
  const [selectedResult, setSelectedResult] = useState('')
  const documentQuery = useQuery({ queryKey: ['document', documentId], queryFn: () => api.document(documentId), enabled: !!documentId })
  const document = documentQuery.data
  const pagesQuery = useQuery({ queryKey: ['pages', documentId], queryFn: () => api.pages(documentId), enabled: !!document })
  const recognitionQuery = useQuery({ queryKey: ['recognition', documentId], queryFn: () => api.recognition(documentId), enabled: !!document, refetchInterval: 5000 })
  const comparisonQuery = useQuery({ queryKey: ['recognition-comparison', documentId], queryFn: () => api.recognitionComparison(documentId), enabled: !!document })
  const projectAccess = me?.projects.find((item) => item.project_id === document?.project_id)
  const canRecognize = isAdmin || projectAccess?.permissions.includes('recognition.run') === true
  const canExtract = isAdmin || projectAccess?.permissions.includes('extraction.run') === true
  const templates = useQuery({ queryKey: ['templates', document?.project_id], queryFn: () => api.templates(document!.project_id), enabled: !!document && canExtract })
  const approvedTemplates = (templates.data ?? []).filter((item) => item.is_approved)
  const records = useQuery({ queryKey: ['document-records', documentId], queryFn: () => {
    const params = new URLSearchParams({ document_id: documentId, page: '1', page_size: '25' })
    return api.records(document!.project_id, params)
  }, enabled: !!document && (canExtract || !!projectAccess) })
  const [selectedPage, setSelectedPage] = useState('')
  const pages = pagesQuery.data ?? []
  const currentPage = pages.find((page) => page.id === selectedPage) ?? pages[0]
  const recognition = recognitionQuery.data ?? []
  const currentResults = recognition.filter((result) => result.page_id === currentPage?.id)
    .sort((a, b) => (b.created_at ?? '').localeCompare(a.created_at ?? ''))
  const result = currentResults.find((item) => item.id === selectedResult) ?? currentResults[0]

  useEffect(() => { if (document?.project_id) setProjectId(document.project_id) }, [document?.project_id])
  useEffect(() => {
    if (!selectedPage && pages.length) setSelectedPage(pages[0].id)
    if (document?.detected_language && ['fr', 'es', 'it'].includes(document.detected_language)) setLanguage(document.detected_language as 'fr' | 'es' | 'it')
  }, [pages, selectedPage, document?.detected_language])
  useEffect(() => { if (currentResults.length && !currentResults.some((item) => item.id === selectedResult)) setSelectedResult(currentResults[0].id) }, [currentResults, selectedResult])

  const render = useMutation({ mutationFn: () => api.renderDocument(documentId), onSuccess: async (response) => {
    await queryClient.invalidateQueries({ queryKey: ['document', documentId] }); await queryClient.invalidateQueries({ queryKey: ['pages', documentId] })
    notify(`Rendered ${response.total_pages} pages.`, 'success')
  }, onError: (error) => notify(error.message, 'error') })
  const assess = useMutation({ mutationFn: () => api.assessPageQuality(currentPage!.id), onSuccess: async (response) => {
    setPreprocessingProfile(response.recommended_profile as typeof preprocessingProfile)
    await queryClient.invalidateQueries({ queryKey: ['pages', documentId] })
    notify(`Page quality assessed. Recommended profile: ${response.recommended_profile.replaceAll('_', ' ')}.`, 'success')
  }, onError: (error) => notify(error.message, 'error') })
  const recognize = useMutation({ mutationFn: () => api.recognize(documentId, { language, text_mode: textMode, quality, batch_size: 1,
    ...(preprocessingProfile ? { preprocessing_profile: preprocessingProfile } : {}) }), onSuccess: (job) => {
    addRecentJob(job.job_id); navigate(`/processing?job=${encodeURIComponent(job.job_id)}`)
  }, onError: (error) => notify(error.message, 'error') })
  const extract = useMutation({ mutationFn: () => api.queueExtraction(documentId, templateId), onSuccess: (job) => {
    addRecentJob(job.job_id); navigate(`/processing?job=${encodeURIComponent(job.job_id)}`)
  }, onError: (error) => notify(error.message, 'error') })

  if (documentQuery.isLoading) return <LoadingBlock rows={5} />
  if (documentQuery.isError || !document) return <><Link to="/projects" className="back-link"><ArrowLeft size={15} />Back to projects</Link><ErrorState error={documentQuery.error} onRetry={() => void documentQuery.refetch()} /></>

  return <>
    <div className="workspace-backline"><Link to={`/projects/${document.project_id}/documents`} className="back-link"><ArrowLeft size={15} />Document library</Link><StatusPill status={document.status} /></div>
    <PageHeading eyebrow={`${document.file_type.toUpperCase()} source · added ${new Date(document.created_at).toLocaleDateString()}`}
      title={document.original_filename} description={`${document.total_pages || 'Not rendered'} pages · ${formatBytes(document.file_size)} · ${document.detected_language?.toUpperCase() ?? 'Language not detected'}`} />
    <section className="document-actions surface">
      {!document.total_pages ? <><div><b>Page images are not ready</b><p>Render the source document into private, authorized page images.</p></div>
        {canRecognize && <button className="button button-primary" onClick={() => render.mutate()} disabled={render.isPending}><FileText size={16} />{render.isPending ? 'Rendering…' : 'Render pages'}</button>}</>
        : <><div><b>Recognition and extraction</b><p>Start a local job for this source. Results remain unverified until reviewed.</p></div>
          {canRecognize && <div className="doc-action-controls"><select aria-label="Recognition language" value={language} onChange={(event) => setLanguage(event.target.value as 'fr' | 'es' | 'it')}><option value="fr">French</option><option value="es">Spanish</option><option value="it">Italian</option></select>
            <select aria-label="Recognition mode" value={textMode} onChange={(event) => setTextMode(event.target.value as 'printed' | 'handwritten')}><option value="printed">Printed</option><option value="handwritten">Handwritten</option></select>
            <select aria-label="Print quality" value={quality} onChange={(event) => setQuality(event.target.value as 'clear' | 'degraded')}><option value="clear">Clear print</option><option value="degraded">Degraded print</option></select>
            <select aria-label="Preprocessing profile" value={preprocessingProfile} onChange={(event) => setPreprocessingProfile(event.target.value as typeof preprocessingProfile)}>
              <option value="">Automatic / no override</option>
              <option value="clean_print">Clean printed</option>
              <option value="degraded_print">Degraded printed</option>
              <option value="historical_handwritten">Historical handwritten</option>
              <option value="low_contrast">Low contrast</option>
              <option value="uneven_illumination">Uneven illumination</option>
              <option value="structured_register">Structured register</option>
            </select>
            {currentPage && <button className="button button-quiet" onClick={() => assess.mutate()} disabled={assess.isPending}>{assess.isPending ? 'Assessing…' : 'Assess quality'}</button>}
            <button className="button button-secondary" onClick={() => recognize.mutate()} disabled={recognize.isPending || textMode === 'handwritten'} title={textMode === 'handwritten' ? 'Baseline segmentation is not configured' : undefined}><WandSparkles size={15} />Recognize</button>
          </div>}{canExtract && approvedTemplates.length > 0 && <div className="doc-action-controls"><select aria-label="Extraction template" value={templateId} onChange={(event) => setTemplateId(event.target.value)}><option value="">Choose approved template</option>{approvedTemplates.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select>
            <button className="button button-primary" disabled={!templateId || extract.isPending || !recognition.some((item) => item.status === 'completed' && item.text.trim())} title={!recognition.some((item) => item.status === 'completed' && item.text.trim()) ? 'Complete non-empty recognition before extraction' : undefined} onClick={() => extract.mutate()}>Extract records</button></div>}
          {textMode === 'handwritten' && <p className="callout-warning compact-callout">Handwriting mode needs a page-baseline segmentation file; the current secure API has no segmentation upload/selection flow.</p>}</>}
    </section>
    {render.isError && <ErrorState error={render.error} onRetry={() => render.mutate()} />}
        {pagesQuery.isLoading ? <LoadingBlock rows={4} /> : pagesQuery.isError ? <ErrorState error={pagesQuery.error} onRetry={() => void pagesQuery.refetch()} />
      : <div className="inspection-layout">
        <div className="inspection-viewer"><DocumentViewer pages={pages} recognition={recognition}
          selectedSourceId={result?.id} /></div>
        <aside className="inspection-side">
          <div className="side-panel-heading"><div><span className="eyebrow">Source transcription</span><h2>Recognition</h2></div><button className="icon-button" aria-label="Refresh recognition" onClick={() => void recognitionQuery.refetch()}><RefreshCw size={15} /></button></div>
          {recognitionQuery.isLoading ? <LoadingBlock rows={3} /> : recognitionQuery.isError ? <ErrorState error={recognitionQuery.error} onRetry={() => void recognitionQuery.refetch()} />
            : currentResults.length ? <>
              <label className="field-label">Recognition result<select value={result?.id ?? ''} onChange={(event) => setSelectedResult(event.target.value)}>{currentResults.map((item) => <option value={item.id} key={item.id}>{item.selected_engine ?? 'No engine'} · {new Date(item.created_at ?? '').toLocaleString()}</option>)}</select></label>
              <div className="recognition-meta"><span>{result?.language.toUpperCase()} · {result?.text_mode}</span><span>{result?.selected_engine ?? 'No selected engine'}</span></div>
              <pre className="transcription-text">{result?.text || 'No text was returned for this page.'}</pre>
              {result?.confidence !== null && result?.confidence !== undefined && <p className="confidence-note">Engine confidence {result.confidence.toFixed(3)} · not verified accuracy</p>}
              {result?.routing_reason && <details className="provenance-details"><summary>Model provenance</summary><p>{result.routing_reason}</p><p>{result.model_id} {result.engine_version && `· ${result.engine_version}`}</p>
                {(result.raw_predictions ?? []).map((raw, index) => { const item = raw as { engine?: string; model_id?: string; confidence?: number | null; text?: string; error?: string | null }
                  return <div key={index} className="prediction-row"><b>{item.engine}</b><span>{item.model_id}</span><small>{item.error || item.text || 'Empty prediction'}{item.confidence != null ? ` · ${item.confidence.toFixed(3)}` : ''}</small></div> })}</details>}
            </> : <EmptyState title="No recognition yet">Render the page, then start a recognition job.</EmptyState>}
          {currentPage?.quality_assessment && <div className="quality-assessment-panel">
            <b>Page quality assessment</b>
            <small>{currentPage.preprocessing_profile?.replaceAll('_', ' ') ?? 'Profile not selected'}</small>
            <div className="quality-grid">
              <span>Sharpness: {(currentPage.quality_assessment as { sharpness?: { state?: string } }).sharpness?.state ?? 'Unavailable'}</span>
              <span>Contrast: {(currentPage.quality_assessment as { contrast?: { state?: string } }).contrast?.state ?? 'Unavailable'}</span>
              <span>Illumination: {(currentPage.quality_assessment as { illumination?: { state?: string } }).illumination?.state ?? 'Unavailable'}</span>
              <span>Handwriting: {(currentPage.quality_assessment as { layout?: { handwriting?: { prediction?: string } } }).layout?.handwriting?.prediction ?? 'Unknown'}</span>
            </div>
          </div>}
          {comparisonQuery.data && <details className="provenance-details">
            <summary>Recognition alternatives</summary>
            {comparisonQuery.data.pages.filter((item) => item.page_id === currentPage?.id).map((item) => <div key={item.recognition_result_id}>
              <p>Selected: {item.selected_engine ?? 'None'} · {item.selected_text || 'No text'}</p>
              <small>{JSON.stringify(item.comparison ?? { uncertainty: 'unavailable' })}</small>
            </div>)}
          </details>}
          <div className="side-panel-heading side-panel-secondary"><div><span className="eyebrow">Structured extraction</span><h2>Records</h2></div></div>
          {records.data?.items.length ? records.data.items.map((record) => <Link key={record.id} className="document-record-link" to={`/verify/${record.id}`}>
            <span><b>Record {record.record_index + 1}</b><small>{record.fields ? Object.keys(record.fields).length : 0} values · {record.model_name ?? 'Local extraction'}</small></span><StatusPill status={record.review_status} /></Link>)
            : records.isError ? <ErrorState error={records.error} onRetry={() => void records.refetch()} />
              : <p className="muted side-empty">No extracted records are available for this source yet.</p>}
        </aside>
      </div>}
  </>
}
function formatBytes(value: number) { return value < 1024 * 1024 ? `${Math.ceil(value / 1024)} KB` : `${(value / (1024 * 1024)).toFixed(1)} MB` }
