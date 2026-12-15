import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, ArrowLeft, Check, ChevronDown, CircleHelp, History, LockKeyhole, Send, ShieldCheck, X } from 'lucide-react'
import { Link, useParams } from 'react-router-dom'
import { api, ApiError, definitionForLocator } from '../services/api'
import { useAuth } from '../auth/AuthProvider'
import { DocumentViewer } from '../components/DocumentViewer'
import { ErrorState, LoadingBlock, StatusPill } from '../components/Primitives'
import { useToast } from '../components/Toast'
import type { AuditEvent, FieldSchema, ResultField } from '../types/api'

export function VerificationPage() {
  const { resultId = '' } = useParams<{ resultId: string }>()
  const client = useQueryClient(); const notify = useToast(); const { me, isAdmin } = useAuth()
  const [selectedSourceId, setSelectedSourceId] = useState<string>()
  const [conflict, setConflict] = useState(false)
  const [acknowledgeMissing, setAcknowledgeMissing] = useState(false)
  const resultQuery = useQuery({ queryKey: ['result', resultId], queryFn: () => api.result(resultId) })
  const result = resultQuery.data
  const documentQuery = useQuery({ queryKey: ['document', result?.document_id], queryFn: () => api.document(result!.document_id), enabled: !!result })
  const document = documentQuery.data
  const access = me?.projects.find((item) => item.project_id === document?.project_id)
  const canReview = isAdmin || access?.permissions.includes('record.review') === true
  const canApprove = isAdmin || access?.permissions.includes('record.approve') === true
  const pagesQuery = useQuery({ queryKey: ['pages', result?.document_id], queryFn: () => api.pages(result!.document_id), enabled: !!result })
  const recognitionQuery = useQuery({ queryKey: ['recognition', result?.document_id], queryFn: () => api.recognition(result!.document_id), enabled: !!result })
  const templateQuery = useQuery({ queryKey: ['templates', document?.project_id], queryFn: () => api.templates(document!.project_id), enabled: !!document })
  const auditQuery = useQuery({ queryKey: ['audit', document?.project_id, resultId], queryFn: () => api.audit(document!.project_id, resultId), enabled: !!document && (!!access || isAdmin) })
  const schema = templateQuery.data?.find((item) => item.id === result?.template_id)?.field_schema
  const evidence = useMemo(() => Object.values(result?.fields ?? {}).flatMap((field) => field.evidence ?? []), [result?.fields])
  const recordMutation = useMutation({ mutationFn: (payload: Record<string, unknown>) => api.reviewRecord(resultId, { ...payload, expected_version: result!.version }),
    onSuccess: async (response) => { setConflict(false); await invalidate(); notify(`Record is now ${response.review_status.replaceAll('_', ' ')}.`, 'success') },
    onError: (error) => { if (error instanceof ApiError && error.status === 409) setConflict(true); notify(error.message, 'error') } })
  const invalidate = async () => {
    await client.invalidateQueries({ queryKey: ['result', resultId] }); await client.invalidateQueries({ queryKey: ['audit', document?.project_id, resultId] })
    await client.invalidateQueries({ queryKey: ['records', document?.project_id] }); await client.invalidateQueries({ queryKey: ['summary', document?.project_id] })
  }
  const submit = (action: string) => recordMutation.mutate({ action })

  if (resultQuery.isLoading) return <LoadingBlock rows={7} />
  if (resultQuery.isError || !result) return <><Link to="/projects" className="back-link"><ArrowLeft size={15} />Back to projects</Link><ErrorState error={resultQuery.error} onRetry={() => void resultQuery.refetch()} /></>
  const record = result
  if (documentQuery.isLoading || !document) return <LoadingBlock rows={6} />
  const fields = Object.entries(record.fields ?? {})
  const recordStatus = record.review_status
  const reviewable = fields.filter(([fieldId]) => {
    const definition = schema && definitionForLocator(schema.fields, fieldId)
    return !(definition?.data_type === 'list' && definition.items?.data_type === 'object' && Object.keys(record.fields).some((key) => key.startsWith(`${fieldId}[`)))
  })
  const allReviewed = reviewable.length > 0 && reviewable.every(([fieldId, item]) => {
    if (['approved', 'edited'].includes(item.review?.status ?? '')) return true
    return item.review?.status === 'missing' && definitionForLocator(schema?.fields ?? [], fieldId)?.constraints.allow_missing_approval === true
  })
  const missingAckRequired = fields.some(([fieldId, item]) => item.review?.status === 'missing' && definitionForLocator(schema?.fields ?? [], fieldId)?.constraints.allow_missing_approval === true)

  return <div className="verification-page">
    <div className="verification-topline"><Link to={`/projects/${document.project_id}/records`} className="back-link"><ArrowLeft size={15} />Record explorer</Link>
      <div className="verification-top-status">{record.human_verified && <span className="verified-mark"><ShieldCheck size={15} />Human verified</span>}<StatusPill status={recordStatus} /></div></div>
    <div className="verification-heading"><div><span className="eyebrow">RECORD #{String(record.record_index + 1).padStart(4, '0')} · TEMPLATE V{record.template_version}</span>
      <h1>{document.original_filename}</h1><p>{record.model_name ?? 'Extraction model unavailable'} · Created {new Date(record.created_at).toLocaleString()} · Version {record.version}</p></div>
      <div className="record-actions">
        {canReview && ['machine_draft', 'in_review'].includes(recordStatus) && <button className="button button-secondary" disabled={recordMutation.isPending || !allReviewed} title={!allReviewed ? 'Resolve every required field before submission.' : undefined} onClick={() => submit('submit')}><Send size={15} />Submit for approval</button>}
        {canApprove && recordStatus === 'submitted' && <><button className="button button-quiet" disabled={recordMutation.isPending} onClick={() => submit('reject')}><X size={15} />Reject record</button>
          {missingAckRequired && <label className="missing-ack"><input type="checkbox" checked={acknowledgeMissing} onChange={(event) => setAcknowledgeMissing(event.target.checked)} />Acknowledge allowed missing values</label>}
          <button className="button button-primary" disabled={recordMutation.isPending || !allReviewed || (missingAckRequired && !acknowledgeMissing)} onClick={() => { if (allReviewed && window.confirm('Approve this record as human verified?')) recordMutation.mutate({ action: 'approve', acknowledge_missing: acknowledgeMissing }) }}><ShieldCheck size={15} />Approve record</button></>}
        {canReview && ['approved', 'rejected', 'submitted'].includes(recordStatus) && <button className="button button-quiet" onClick={() => submit('reopen')}>Reopen review</button>}
      </div></div>
    {conflict && <div className="callout-warning conflict-banner" role="alert"><AlertTriangle size={17} /><span>This record changed elsewhere. Your field drafts are still open. Reload the current record when ready.</span>
      <button className="button button-small button-secondary" onClick={() => { setConflict(false); void invalidate() }}>Reload current version</button></div>}
    {!canReview && <div className="callout-info"><LockKeyhole size={15} />Your role can inspect this record but cannot change review state.</div>}
    {record.validation_results && <div className="quality-assessment-panel">
      <b>Extraction validation summary</b>
      <div className="quality-grid">
        <span>Fields: {(record.validation_results as { field_count?: number }).field_count ?? 0}</span>
        <span>Missing: {(record.validation_results as { missing_count?: number }).missing_count ?? 0}</span>
        <span>Unsupported: {(record.validation_results as { unsupported_count?: number }).unsupported_count ?? 0}</span>
        <span>Ambiguous/conflicting: {(record.validation_results as { ambiguous_count?: number }).ambiguous_count ?? 0}</span>
      </div>
    </div>}
    <div className="verification-split">
      <div className="verification-image-column">
        {pagesQuery.isLoading ? <LoadingBlock rows={5} /> : pagesQuery.isError ? <ErrorState error={pagesQuery.error} onRetry={() => void pagesQuery.refetch()} />
          : <DocumentViewer pages={pagesQuery.data ?? []} evidence={evidence}
            recognition={recognitionQuery.data ?? []} selectedSourceId={selectedSourceId} />}
        <div className="confidence-caution"><CircleHelp size={15} /><span>OCR/HTR confidence is an engine score. It does not prove a field is correct.</span></div>
      </div>
      <div className="review-panel">
        <div className="review-panel-heading"><div><span className="eyebrow">EVIDENCE-LED REVIEW</span><h2>Extracted fields</h2></div><span>{fields.length} values</span></div>
        {templateQuery.isLoading ? <LoadingBlock rows={3} /> : !schema ? <div className="callout-warning">The schema for this template version is unavailable. Values remain visible; review actions that require schema validation are disabled.</div>
          : <div className="field-review-list">{fields.map(([fieldId, field]) => <FieldReviewCard key={fieldId} resultId={record.id} fieldId={fieldId} field={field} schema={schema}
            expectedVersion={record.version} editable={canReview && !!schema} onEvidence={setSelectedSourceId} onSuccess={invalidate} onConflict={() => setConflict(true)} />)}</div>}
        <AuditHistory items={auditQuery.data?.items ?? []} loading={auditQuery.isLoading} error={auditQuery.error} onRetry={() => void auditQuery.refetch()} />
      </div>
    </div>
  </div>
}

function FieldReviewCard({ resultId, fieldId, field, schema, expectedVersion, editable, onEvidence, onSuccess, onConflict }: {
  resultId: string; fieldId: string; field: ResultField; schema: FieldSchema; expectedVersion: number; editable: boolean
  onEvidence: (source: string) => void; onSuccess: () => Promise<void>; onConflict: () => void
}) {
  const notify = useToast()
  const definition = definitionForLocator(schema.fields, fieldId)
  const [draft, setDraft] = useState(() => printable(field.review?.status === 'edited' ? field.review.value : field.raw_value))
  const [notes, setNotes] = useState(field.review?.notes ?? '')
  const [expanded, setExpanded] = useState(false)
  const mutation = useMutation({ mutationFn: async (payload: Record<string, unknown>) => api.reviewField(resultId, fieldId, { ...payload, expected_version: expectedVersion }),
    onSuccess: async () => { await onSuccess(); notify(`${definition?.display_name ?? fieldId} review saved.`, 'success') },
    onError: (error) => { if (error instanceof ApiError && error.status === 409) onConflict(); notify(error.message, 'error') } })
  const action = (name: string, extra: Record<string, unknown> = {}) => mutation.mutate({ action: name, notes: notes || undefined, ...extra })
  const evidence = (field.evidence ?? []).filter((item) => item.source_id && item.quote)
  const reviewed = field.review?.status
  const editValue = () => {
    let value: unknown = draft
    try {
      if (definition?.data_type === 'integer') value = Number.parseInt(draft, 10)
      else if (definition?.data_type === 'decimal') value = Number(draft)
      else if (definition?.data_type === 'boolean') value = draft.trim().toLowerCase() === 'true'
      else if (['object', 'list'].includes(definition?.data_type ?? '')) value = JSON.parse(draft)
    } catch { notify('Use a valid number, boolean or JSON value.', 'error'); return }
    action('edit', { value, evidence: evidence.map((item) => ({ source_id: item.source_id, quote: item.quote })) })
  }

  return <article className={`field-review-card field-state-${field.status}`}>
    <div className="field-review-head"><div><span className="field-type-label">{definition?.data_type ?? 'field'}</span><h3>{definition?.display_name ?? fieldId}</h3><code>{fieldId}</code></div>
      <div className="field-state-tags"><StatusPill status={reviewed ?? field.status} />{definition?.required && <span className="required-dot">Required</span>}</div></div>
    <div className="machine-value"><span className="value-label">Machine prediction</span><div>{printable(field.raw_value) || <span className="muted">No value returned</span>}</div>
      {field.normalized_value !== field.raw_value && field.normalized_value != null && <small>Normalized: {printable(field.normalized_value)}</small>}</div>
    {reviewed === 'edited' && <div className="reviewed-value"><span>Reviewer correction</span><b>{printable(field.review?.value)}</b></div>}
    {editable && <div className="field-edit-area"><label className="field-label">Correction<textarea rows={typeof field.raw_value === 'object' ? 3 : 2} value={draft} onChange={(event) => setDraft(event.target.value)} /></label>
      <label className="field-label">Reviewer note<textarea rows={1} maxLength={4000} value={notes} onChange={(event) => setNotes(event.target.value)} placeholder="Optional review context" /></label></div>}
    {field.issues?.length ? <div className="issue-list">{field.issues.map((issue) => <span key={issue}><AlertTriangle size={13} />{issue.replaceAll('_', ' ')}</span>)}</div> : null}
    {field.candidates?.length ? <details className="candidate-list" open={expanded} onToggle={(event) => setExpanded((event.currentTarget as HTMLDetailsElement).open)}><summary>Alternative candidates ({field.candidates.length})<ChevronDown size={14} /></summary>
      {field.candidates.map((candidate, index) => <div className="candidate-row" key={`${index}-${String(candidate.raw_value)}`}><span><b>{printable(candidate.raw_value)}</b><small>{candidate.source ?? 'Alternative prediction'}</small></span>
        {editable && <button className="button button-small button-quiet" onClick={() => action('select_candidate', { candidate_index: index, evidence: candidate.evidence?.map((item) => ({ source_id: item.source_id, quote: item.quote })) })}>Select</button>}</div>)}</details> : null}
    {evidence.length > 0 && <div className="field-evidence"><span className="value-label">Source evidence · {evidence.length} span{evidence.length === 1 ? '' : 's'}</span>
      {evidence.map((item, index) => <button className="evidence-quote" key={`${item.source_id}-${index}`} onClick={() => onEvidence(item.source_id)}>
        <span className="evidence-page">Page {item.page_number}</span><q>{item.quote}</q><small>{item.granularity ?? 'source'}{item.geometry || item.polygon ? ' · coordinates stored' : ' · precise coordinates unavailable'}</small></button>)}</div>}
    <details className="machine-details"><summary>Machine provenance and raw value</summary><pre>{JSON.stringify({ raw_value: field.raw_value, normalized_value: field.normalized_value,
      evidence: field.evidence, candidates: field.candidates }, null, 2)}</pre></details>
    {editable && <div className="field-review-actions"><button className="button button-small button-secondary" disabled={mutation.isPending} onClick={editValue}><Check size={13} />Save correction</button>
      <button className="button button-small button-quiet" onClick={() => action('approve')} disabled={mutation.isPending}>Approve field</button>
      <button className="button button-small button-quiet" onClick={() => action('missing')} disabled={mutation.isPending}>Missing</button>
      <button className="button button-small button-quiet" onClick={() => action('illegible')} disabled={mutation.isPending}>Illegible</button>
      <button className="button button-small button-quiet" onClick={() => action('ambiguous')} disabled={mutation.isPending}>Ambiguous</button>
      <button className="button button-small button-quiet" onClick={() => action('reject')} disabled={mutation.isPending}>Reject field</button>
      {reviewed && <button className="button button-small button-quiet" onClick={() => action('reopen')} disabled={mutation.isPending}>Reopen field</button>}</div>}
  </article>
}

function AuditHistory({ items, loading, error, onRetry }: { items: AuditEvent[]; loading: boolean; error: unknown; onRetry: () => void }) {
  return <section className="audit-panel"><div className="side-panel-heading"><div><span className="eyebrow">APPEND-ONLY HISTORY</span><h2><History size={17} />Audit trail</h2></div><span>{items.length}</span></div>
    {loading ? <LoadingBlock rows={2} /> : error ? <ErrorState error={error} onRetry={onRetry} /> : items.length ? <div className="audit-list">{items.map((item) => <article key={item.id} className="audit-event">
      <span className="audit-marker" /><div><b>{item.action.replaceAll('_', ' ')}</b><small>{item.reviewer_identity ?? 'System'} · {new Date(item.created_at).toLocaleString()}</small>
        {item.field_id && <code>{item.field_id}</code>}{item.notes && <p>{item.notes}</p>}</div></article>)}</div>
      : <p className="muted side-empty">No audit events are available.</p>}
  </section>
}

function printable(value: unknown): string {
  if (value == null) return ''
  if (typeof value === 'string') return value
  if (typeof value === 'object') return JSON.stringify(value, null, 2)
  return String(value)
}
