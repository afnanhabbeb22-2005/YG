import { useEffect, useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ArrowLeft, ArrowRight, ClipboardCheck, Search } from 'lucide-react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../services/api'
import { useProjectScope } from '../layouts/AppLayout'
import { EmptyState, ErrorState, LoadingBlock, PageHeading, StatusPill } from '../components/Primitives'
import type { ExtractionResult } from '../types/api'

const PAGE_SIZE = 25
export function RecordsPage() {
  const { projectId = '' } = useParams<{ projectId: string }>()
  const { setProjectId } = useProjectScope()
  const [search, setSearch] = useState(''); const [reviewStatus, setReviewStatus] = useState(''); const [fieldStatus, setFieldStatus] = useState(''); const [page, setPage] = useState(1)
  useEffect(() => { if (projectId) setProjectId(projectId) }, [projectId])
  useEffect(() => setPage(1), [search, reviewStatus, fieldStatus])
  const params = useMemo(() => {
    const value = new URLSearchParams({ page: String(page), page_size: String(PAGE_SIZE) })
    if (search.trim()) value.set('q', search.trim())
    if (reviewStatus) value.set('review_status', reviewStatus)
    if (fieldStatus) value.set('field_status', fieldStatus)
    return value
  }, [page, search, reviewStatus, fieldStatus])
  const records = useQuery({ queryKey: ['records', projectId, params.toString()], queryFn: () => api.records(projectId, params), enabled: !!projectId })
  const docs = useQuery({ queryKey: ['documents', projectId], queryFn: () => api.documents(projectId), enabled: !!projectId })
  const templates = useQuery({ queryKey: ['templates', projectId], queryFn: () => api.templates(projectId), enabled: !!projectId })
  const docMap = new Map((docs.data ?? []).map((doc) => [doc.id, doc.original_filename]))
  const templateMap = new Map((templates.data ?? []).map((template) => [template.id, template]))
  const columns = [...new Set((templates.data ?? []).flatMap((template) => template.field_schema.fields.map((field) => field.field_id)))].slice(0, 5)
  const fieldLabels = new Map((templates.data ?? []).flatMap((template) => template.field_schema.fields.map((field) => [field.field_id, field.display_name] as const)))

  return <>
    <PageHeading eyebrow="Project workspace / structured data" title="Record explorer" description="Find extracted records, inspect evidence references and continue human verification." />
    <div className="records-summary"><span><ClipboardCheck size={17} />{records.data?.total ?? 0} matching records</span><span>Values retain their source review state.</span></div>
    <div className="toolbar"><label className="search-field"><Search size={16} /><input aria-label="Search records" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search values, names or dates" /></label>
      <select aria-label="Filter by review status" value={reviewStatus} onChange={(event) => setReviewStatus(event.target.value)}><option value="">All review states</option>{['machine_draft', 'in_review', 'submitted', 'approved', 'rejected'].map((item) => <option value={item} key={item}>{item.replaceAll('_', ' ')}</option>)}</select>
      <select aria-label="Filter by field status" value={fieldStatus} onChange={(event) => setFieldStatus(event.target.value)}><option value="">All field states</option>{['supported', 'missing', 'ambiguous', 'conflicting', 'unsupported'].map((item) => <option key={item}>{item}</option>)}</select>
    </div>
    {records.isLoading ? <LoadingBlock rows={6} /> : records.isError ? <ErrorState error={records.error} onRetry={() => void records.refetch()} />
      : records.data?.items.length ? <><div className="table-wrap"><table className="data-table records-table"><thead><tr><th>Record</th><th>Document / page</th><th>Template</th>{columns.map((column) => <th key={column}>{fieldLabels.get(column) ?? column}</th>)}<th>Review</th><th /></tr></thead>
        <tbody>{records.data.items.map((record) => <RecordRow key={record.id} record={record} columns={columns} fieldLabels={fieldLabels} docName={docMap.get(record.document_id)} templateName={templateMap.get(record.template_id)?.name} />)}</tbody></table></div>
        <div className="pagination"><span>Page {records.data.page} · {records.data.total} total</span><div><button className="button button-quiet button-small" disabled={page <= 1} onClick={() => setPage((value) => value - 1)}><ArrowLeft size={14} />Previous</button>
          <button className="button button-quiet button-small" disabled={page * PAGE_SIZE >= records.data.total} onClick={() => setPage((value) => value + 1)}>Next<ArrowRight size={14} /></button></div></div></>
      : <EmptyState title="No records found">Approved templates and extraction jobs will populate records here.</EmptyState>}
  </>
}

function RecordRow({ record, columns, fieldLabels, docName, templateName }: { record: ExtractionResult; columns: string[]; fieldLabels: Map<string, string>; docName?: string; templateName?: string }) {
  const reviewed = Object.values(record.fields).filter((field) => ['approved', 'edited', 'missing', 'illegible', 'rejected'].includes(field.review?.status ?? '')).length
  const firstEvidence = Object.values(record.fields).flatMap((field) => field.review?.evidence ?? field.evidence ?? [])[0]
  return <tr><td><Link className="record-id" to={`/verify/${record.id}`}>#{String(record.record_index + 1).padStart(4, '0')}<small>{new Date(record.created_at).toLocaleDateString()}</small></Link></td>
    <td><Link className="plain-link" to={`/documents/${record.document_id}`}>{docName ?? record.document_id.slice(0, 8)}</Link><small className="record-page-ref">{firstEvidence ? `Page ${firstEvidence.page_number}` : 'Page not linked'}</small></td><td>{templateName ?? `Template ${record.template_id.slice(0, 8)}`}</td>
    {columns.map((column) => <td key={column} className="record-value"><span className="record-field-label">{fieldLabels.get(column) ?? column}</span>{formatValue(record.fields[column]?.review?.value ?? record.fields[column]?.raw_value)}</td>)}
    <td><span className="review-progress"><i style={{ width: `${record.fields ? Math.round(reviewed / Math.max(Object.keys(record.fields).length, 1) * 100) : 0}%` }} /></span><StatusPill status={record.review_status} /></td>
    <td><Link className="icon-button" to={`/verify/${record.id}`} aria-label={`Review record ${record.id}`}><ArrowRight size={16} /></Link></td></tr>
}
function formatValue(value: unknown) { if (value == null) return <span className="muted">—</span>; if (typeof value === 'object') return <span title={JSON.stringify(value)}>{JSON.stringify(value).slice(0, 90)}</span>; return String(value) }
