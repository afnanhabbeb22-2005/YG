import { ChangeEvent, useEffect, useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowDown, ArrowUp, Download, FileSpreadsheet, RefreshCw, UploadCloud } from 'lucide-react'
import { useParams } from 'react-router-dom'
import { useAuth } from '../auth/AuthProvider'
import { EmptyState, ErrorState, LoadingBlock, PageHeading, StatusPill } from '../components/Primitives'
import { useProjectScope } from '../layouts/AppLayout'
import { useToast } from '../components/Toast'
import { api } from '../services/api'
import type { ExportColumn, FieldDefinition } from '../types/api'

const PAGE_SIZE = 25
const SYSTEM_COLUMNS: ExportColumn[] = [
  { field_path: '__record_id', label: 'Record ID', data_type: 'string', required: false },
  { field_path: '__document_id', label: 'Document ID', data_type: 'string', required: false },
]
function schemaColumns(fields: FieldDefinition[], prefix = ''): ExportColumn[] {
  return fields.flatMap((field) => {
    const path = prefix ? `${prefix}.${field.field_id}` : field.field_id
    if (field.data_type === 'object') return schemaColumns(field.fields ?? [], path)
    if (field.data_type === 'list' && field.items?.data_type === 'object') return schemaColumns(field.items.fields ?? [], `${path}[]`)
    return [{ field_path: path, label: field.display_name || field.field_id, data_type: field.data_type, required: field.required }]
  })
}

export function ExportCenterPage() {
  const { projectId = '' } = useParams<{ projectId: string }>()
  const { project, setProjectId, canProject } = useProjectScope()
  const { isAdmin } = useAuth(); const notify = useToast(); const client = useQueryClient()
  const canExport = isAdmin || canProject('export.create')
  const [templateId, setTemplateId] = useState(''); const [clientTemplateId, setClientTemplateId] = useState('')
  const [mode, setMode] = useState<'verified' | 'draft'>('verified'); const [documentId, setDocumentId] = useState('')
  const [sortBy, setSortBy] = useState<'source_order' | 'newest_first'>('source_order')
  const [page, setPage] = useState(1); const [selected, setSelected] = useState<string[]>([])
  const [filename, setFilename] = useState('archive-export.xlsx'); const [blankValues, setBlankValues] = useState<'blank' | 'status_markers'>('blank')
  const [includeIssues, setIncludeIssues] = useState(false); const [includeEvidence, setIncludeEvidence] = useState(false); const [includeSummary, setIncludeSummary] = useState(false)
  const [dynamicColumns, setDynamicColumns] = useState<ExportColumn[]>([])
  const [worksheet, setWorksheet] = useState(''); const [headerRow, setHeaderRow] = useState(1); const [startRow, setStartRow] = useState(2)
  const [inspect, setInspect] = useState(false); const [mappingDraft, setMappingDraft] = useState<Array<{ column_index: number; header: string; field_path: string }>>([])
  const [activeJob, setActiveJob] = useState('')
  const [batchId, setBatchId] = useState('')

  const templates = useQuery({ queryKey: ['templates', projectId], queryFn: () => api.templates(projectId), enabled: !!projectId })
  const docs = useQuery({ queryKey: ['documents', projectId], queryFn: () => api.documents(projectId), enabled: !!projectId })
  const recordsParams = useMemo(() => new URLSearchParams({ page: String(page), page_size: String(PAGE_SIZE), ...(documentId ? { document_id: documentId } : {}), ...(templateId ? { template_id: templateId } : {}) }), [page, documentId, templateId])
  const records = useQuery({ queryKey: ['records', projectId, recordsParams.toString()], queryFn: () => api.records(projectId, recordsParams), enabled: !!projectId && !!templateId })
  const workbookTemplates = useQuery({ queryKey: ['client-export-templates', projectId], queryFn: () => api.clientExportTemplates(projectId), enabled: !!projectId && canExport })
  const batches = useQuery({ queryKey: ['bulk-batches', projectId], queryFn: () => api.bulkBatches(projectId), enabled: !!projectId && canExport })
  const selectedWorkbook = workbookTemplates.data?.find((item) => item.id === clientTemplateId)
  const savedMapping = selectedWorkbook?.mapping_config as { extraction_template_id?: string; worksheet?: string; header_row?: number; start_row?: number } | null
  const extractionTemplate = templates.data?.find((item) => item.id === templateId)
  const headerQuery = useQuery({ queryKey: ['export-template-headers', clientTemplateId, worksheet, headerRow, templateId],
    queryFn: () => api.exportTemplateHeaders(clientTemplateId, worksheet, headerRow, templateId),
    enabled: inspect && !!clientTemplateId && !!worksheet && !!templateId })
  const history = useQuery({ queryKey: ['exports', projectId], queryFn: () => api.exportHistory(projectId), enabled: !!projectId && canExport,
    refetchInterval: (query) => query.state.data?.items.some((job) => ['queued', 'running'].includes(job.status)) ? 2500 : false })
  const active = useQuery({ queryKey: ['export-job', activeJob], queryFn: () => api.exportJob(activeJob), enabled: !!activeJob,
    refetchInterval: (query) => ['queued', 'running'].includes(query.state.data?.status ?? '') ? 1500 : false })

  useEffect(() => { if (projectId && project?.id !== projectId) setProjectId(projectId) }, [projectId, project?.id])
  useEffect(() => { setPage(1); setSelected([]) }, [documentId, templateId])
  useEffect(() => {
    if (!extractionTemplate) { setDynamicColumns([]); return }
    setDynamicColumns([...schemaColumns(extractionTemplate.field_schema.fields), ...SYSTEM_COLUMNS])
  }, [extractionTemplate?.id, extractionTemplate?.version])
  useEffect(() => { if (selectedWorkbook?.worksheet_names.length && !selectedWorkbook.worksheet_names.includes(worksheet)) setWorksheet(selectedWorkbook.worksheet_names[0]) }, [selectedWorkbook?.id])
  useEffect(() => {
    const headers = headerQuery.data?.suggestions
    if (!headers) return
    setMappingDraft(headers.map((header) => ({ column_index: header.column_index, header: header.header,
      field_path: header.suggestion ?? '' })))
  }, [headerQuery.dataUpdatedAt])

  const upload = useMutation({ mutationFn: (file: File) => api.uploadExportTemplate(projectId, file), onSuccess: async (item) => {
    await client.invalidateQueries({ queryKey: ['client-export-templates', projectId] }); setClientTemplateId(item.id)
    notify('Original workbook saved. Suggestions are not approved until you save a mapping.', 'success')
  }, onError: (error) => notify(error.message, 'error') })
  const saveMapping = useMutation({ mutationFn: () => api.saveExportMapping(clientTemplateId, {
    extraction_template_id: templateId, worksheet, header_row: headerRow, start_row: startRow,
    columns: mappingDraft.filter((item) => item.field_path).map((item) => {
      const field = [...schemaColumns(extractionTemplate?.field_schema.fields ?? []), ...SYSTEM_COLUMNS].find((column) => column.field_path === item.field_path)
      return { ...field, field_path: item.field_path, label: item.header || field?.label || item.field_path,
        column_index: item.column_index }
    }), blank_values: blankValues, include_issues: includeIssues, include_evidence: includeEvidence, include_summary: includeSummary,
  }), onSuccess: async () => { await client.invalidateQueries({ queryKey: ['client-export-templates', projectId] }); notify('Mapping saved and approved for this project.', 'success') }, onError: (error) => notify(error.message, 'error') })
  const create = useMutation({ mutationFn: async () => {
    let allowPartial = false
    if (batchId) {
      const monitor = await api.bulkMonitor(batchId)
      const failures = (monitor.counts.upload_failed ?? 0) + (monitor.counts.failed ?? 0) + (monitor.counts.cancelled ?? 0)
      const included = monitor.counts.completed ?? 0
      const total = monitor.counts.total ?? 0
      const duplicates = monitor.counts.duplicates ?? 0
      const excluded = Math.max(total - included, 0)
      const notCompleted = Math.max(total - included - duplicates, 0)
      if (notCompleted > 0) {
        if (!window.confirm(`Partial batch export: ${included} of ${total} documents completed; ${excluded} will be excluded (${failures} failed or cancelled; ${duplicates} duplicates). Continue?`)) return null
        allowPartial = true
      }
    }
    return api.createExport(projectId, {
      mode, extraction_template_id: templateId, client_template_id: clientTemplateId || null,
      batch_id: batchId || null, allow_partial: allowPartial,
      document_id: selected.length ? null : documentId || null, record_ids: selected,
      output_filename: filename, sort_by: sortBy, columns: clientTemplateId ? [] : dynamicColumns, blank_values: blankValues,
      include_issues: includeIssues, include_evidence: includeEvidence, include_summary: includeSummary,
    })
  }, onSuccess: async (job) => { if (!job) return; setActiveJob(job.job_id); await client.invalidateQueries({ queryKey: ['exports', projectId] }); notify('Export queued for background processing.', 'success') }, onError: (error) => notify(error.message, 'error') })
  const retry = useMutation({ mutationFn: api.retryExport, onSuccess: async (job) => { setActiveJob(job.job_id); await client.invalidateQueries({ queryKey: ['exports', projectId] }) }, onError: (error) => notify(error.message, 'error') })

  const onWorkbook = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]; event.target.value = ''
    if (file && file.name.toLowerCase().endsWith('.xlsx') && file.size <= 20 * 1024 * 1024) upload.mutate(file)
    else if (file) notify('Choose an XLSX workbook no larger than 20 MB.', 'error')
  }
  const moveColumn = (index: number, delta: number) => setDynamicColumns((current) => {
    const next = [...current]; const target = index + delta
    if (target < 0 || target >= next.length) return current
    ;[next[index], next[target]] = [next[target], next[index]]
    return next
  })
  const toggleRecord = (id: string) => setSelected((current) => current.includes(id) ? current.filter((item) => item !== id) : [...current, id])
  const allTemplates = (templates.data ?? []).filter((item) => item.is_approved)
  const selectedBatch = (batches.data?.items ?? []).find((item) => item.batch_id === batchId)
  const batchIsTerminal = !batchId || ['completed', 'failed', 'cancelled'].includes(selectedBatch?.status ?? '')
  const mappingMatchesCurrent = !!selectedWorkbook?.mapping_approved && savedMapping?.extraction_template_id === templateId
    && savedMapping?.worksheet === worksheet && savedMapping?.header_row === headerRow && savedMapping?.start_row === startRow
  const canSubmit = canExport && !!templateId && (!clientTemplateId || mappingMatchesCurrent) && batchIsTerminal

  return <>
    <PageHeading eyebrow="Project workspace / verified data" title="Export center" description="Build client workbooks from approved extraction schemas. Every export records its source record versions and requester." />
    {!canExport ? <div className="callout-warning">Your project role can review records but does not have permission to create or download exports.</div> : <>
      <div className="export-grid">
        <section className="surface export-setup">
          <div className="section-heading"><span className="export-step">01</span><div><h2>Choose records</h2><p>Export all matching records, a document, or selected rows on the current result page.</p></div></div>
          <div className="export-controls"><label className="field-label">Approved extraction template<select value={templateId} onChange={(event) => setTemplateId(event.target.value)}><option value="">Choose a template</option>{allTemplates.map((item) => <option key={item.id} value={item.id}>{item.name} · v{item.version}</option>)}</select></label>
            <label className="field-label">Document scope<select value={documentId} onChange={(event) => { setDocumentId(event.target.value); if (event.target.value) setBatchId('') }}><option value="">Entire project</option>{(docs.data ?? []).map((doc) => <option key={doc.id} value={doc.id}>{doc.original_filename}</option>)}</select></label>
            <label className="field-label">Bulk batch scope<select value={batchId} onChange={(event) => { setBatchId(event.target.value); if (event.target.value) setDocumentId('') }}><option value="">No batch restriction</option>{(batches.data?.items ?? []).map((batch) => <option key={batch.batch_id} value={batch.batch_id}>{batch.batch_id.slice(0,8)} · {batch.status} · {batch.processed_count}/{batch.uploaded_count}</option>)}</select></label></div>
          {batchId && !batchIsTerminal && <p className="field-hint">Wait for this batch to reach a terminal state before creating its workbook.</p>}
          <div className="mode-options"><label className={`mode-option ${mode === 'verified' ? 'mode-option-active' : ''}`}><input type="radio" name="export-mode" checked={mode === 'verified'} onChange={() => setMode('verified')} /><b>Verified export</b><span>Only human-approved records are included. Unresolved records are counted and excluded.</span></label>
            <label className={`mode-option ${mode === 'draft' ? 'mode-option-active' : ''}`}><input type="radio" name="export-mode" checked={mode === 'draft'} onChange={() => setMode('draft')} /><b>Draft export</b><span>Includes unreviewed records and marks their review state in optional issue details.</span></label></div>
          {mode === 'draft' && <div className="callout-warning">Draft data is unverified and is not client-ready. Missing or unsupported values remain blank unless status markers are selected.</div>}
          {templateId && <>
            <div className="records-select-head"><b>Record selection</b><span>{selected.length ? `${selected.length} selected` : 'No row selection: use the chosen scope'}</span></div>
            {records.isLoading ? <LoadingBlock rows={3} /> : records.isError ? <ErrorState error={records.error} onRetry={() => void records.refetch()} /> : records.data?.items.length ? <>
              <div className="export-record-list">{records.data.items.map((record) => <label key={record.id} className="export-record-row"><input type="checkbox" checked={selected.includes(record.id)} onChange={() => toggleRecord(record.id)} /><span><b>Record {record.record_index + 1}</b><small>{record.id.slice(0, 8)} · {record.review_status} · v{record.version}</small></span><StatusPill status={record.review_status} /></label>)}</div>
              <div className="pagination"><span>Page {records.data.page} of {Math.max(1, Math.ceil(records.data.total / PAGE_SIZE))} · {records.data.total} records</span><div><button className="button button-quiet button-small" disabled={page <= 1} onClick={() => setPage((value) => value - 1)}>Previous</button><button className="button button-quiet button-small" disabled={page * PAGE_SIZE >= records.data.total} onClick={() => setPage((value) => value + 1)}>Next</button></div></div>
            </> : <EmptyState title="No records for this template">Extraction results will appear here.</EmptyState>}
          </>}
        </section>

        <section className="surface export-setup">
          <div className="section-heading"><span className="export-step">02</span><div><h2>Shape the workbook</h2><p>Arrange dynamic columns or map schema fields to a client workbook.</p></div></div>
          <label className="field-label">Output filename<input value={filename} maxLength={255} onChange={(event) => setFilename(event.target.value)} placeholder="archive-export.xlsx" /></label>
          <label className="field-label">Record order<select value={sortBy} onChange={(event) => setSortBy(event.target.value as 'source_order' | 'newest_first')}><option value="source_order">Document and record order</option><option value="newest_first">Newest extraction first</option></select></label>
          <label className="field-label">Blank field handling<select value={blankValues} onChange={(event) => setBlankValues(event.target.value as 'blank' | 'status_markers')}><option value="blank">Leave missing and illegible values blank</option><option value="status_markers">Write [MISSING] / [ILLEGIBLE] markers</option></select></label>
          {!clientTemplateId ? <><label className="guideline-file-picker export-template-picker"><input type="file" accept=".xlsx" onChange={onWorkbook} disabled={upload.isPending} /><UploadCloud size={17} /><span><b>{upload.isPending ? 'Validating workbook…' : 'Use client workbook template'}</b><small>XLSX · up to 20 MB · original is retained</small></span></label><div className="export-column-editor"><div className="records-select-head"><b>Output columns</b><span>Reorder and name output columns</span></div>{dynamicColumns.length ? dynamicColumns.map((column, index) => <div className="export-column-row" key={column.field_path}><div className="export-order"><button aria-label="Move column up" disabled={index === 0} onClick={() => moveColumn(index, -1)}><ArrowUp size={14} /></button><button aria-label="Move column down" disabled={index === dynamicColumns.length - 1} onClick={() => moveColumn(index, 1)}><ArrowDown size={14} /></button></div><input aria-label={`Column label ${column.field_path}`} value={column.label} onChange={(event) => setDynamicColumns((items) => items.map((item, i) => i === index ? { ...item, label: event.target.value } : item))} /><code>{column.field_path}</code><small>{column.required ? 'required' : column.data_type}</small></div>) : <p className="field-hint">Choose an approved extraction template to derive columns.</p>}</div></>
          : <div className="client-template-card"><div className="client-template-title"><FileSpreadsheet size={18} /><span><b>{selectedWorkbook?.original_filename}</b><small>Original workbook is preserved separately.</small></span>{selectedWorkbook && <a className="button button-quiet button-small" href={api.clientExportTemplateOriginal(selectedWorkbook.id)}>Original</a>}<button className="button button-quiet button-small" onClick={() => { setClientTemplateId(''); setInspect(false) }}>Use new workbook</button></div>
              <div className="export-controls"><label className="field-label">Worksheet<select value={worksheet} onChange={(event) => { setWorksheet(event.target.value); setInspect(false) }}>{selectedWorkbook?.worksheet_names.map((name) => <option key={name}>{name}</option>)}</select></label><label className="field-label">Header row<input type="number" min={1} max={500} value={headerRow} onChange={(event) => { setHeaderRow(Number(event.target.value)); setInspect(false) }} /></label><label className="field-label">First output row<input type="number" min={2} value={startRow} onChange={(event) => setStartRow(Number(event.target.value))} /></label></div>
              <button className="button button-secondary button-small" disabled={!templateId || !worksheet} onClick={() => setInspect(true)}><RefreshCw size={14} />Inspect headers and suggest mappings</button>
              {headerQuery.isLoading && <LoadingBlock rows={2} />}{headerQuery.isError && <ErrorState error={headerQuery.error} onRetry={() => void headerQuery.refetch()} />}
              {headerQuery.data && <><p className="field-hint">Suggestions are unapproved. Map the required schema fields to the workbook’s existing column order, then save to approve.</p><div className="mapping-table">{mappingDraft.map((item) => <div className="mapping-row" key={item.column_index}><b>{item.header || `Column ${item.column_index}`}</b><select aria-label={`Map column ${item.header}`} value={item.field_path} onChange={(event) => setMappingDraft((current) => current.map((row) => row.column_index === item.column_index ? { ...row, field_path: event.target.value } : row))}><option value="">Do not map</option>{[...schemaColumns(extractionTemplate?.field_schema.fields ?? []), ...SYSTEM_COLUMNS].map((field) => <option key={field.field_path} value={field.field_path}>{field.label} · {field.field_path}</option>)}</select></div>)}</div><button className="button button-primary button-small" disabled={saveMapping.isPending || !mappingDraft.some((item) => item.field_path)} onClick={() => saveMapping.mutate()}>Save and approve mapping</button></>}
              {clientTemplateId && !mappingMatchesCurrent && selectedWorkbook?.mapping_approved && <p className="field-hint">Inspect and save a mapping for the selected schema, worksheet and row settings before exporting.</p>}
            </div>}
          <div className="export-options"><label><input type="checkbox" checked={includeIssues} onChange={(event) => setIncludeIssues(event.target.checked)} />Add review issues worksheet</label><label><input type="checkbox" checked={includeEvidence} onChange={(event) => setIncludeEvidence(event.target.checked)} />Add evidence worksheet</label><label><input type="checkbox" checked={includeSummary} onChange={(event) => setIncludeSummary(event.target.checked)} />Add processing summary worksheet</label></div>
          <button className="button button-primary export-submit" disabled={!canSubmit || create.isPending || !filename.trim()} onClick={() => create.mutate()}><FileSpreadsheet size={16} />{create.isPending ? 'Queueing…' : mode === 'verified' ? 'Create verified workbook' : 'Create draft workbook'}</button>
        </section>
      </div>
      {active.data && <section className="surface export-active-job"><div><span className="eyebrow">CURRENT EXPORT</span><h2>{active.data.filename}</h2><p>{active.data.mode} · {active.data.summary.included_count ?? 0} included · {active.data.summary.excluded_total ?? 0} excluded</p></div><StatusPill status={active.data.status} />
        {['queued', 'running'].includes(active.data.status) && <div className="upload-progress full-progress"><i style={{ width: `${active.data.progress}%` }} /></div>}{active.data.error_message && <div className="form-error-text" role="alert">{active.data.error_message}</div>}
        {active.data.has_download && <a className="button button-primary" href={api.exportDownload(active.data.job_id)}><Download size={15} />Download workbook</a>}</section>}
      <section className="surface export-history"><div className="section-heading"><span className="export-step">03</span><div><h2>Export history</h2><p>Protected downloads and recorded inclusion/exclusion counts for this project.</p></div></div>
        {history.isLoading ? <LoadingBlock rows={3} /> : history.isError ? <ErrorState error={history.error} onRetry={() => void history.refetch()} /> : history.data?.items.length ? <div className="table-wrap"><table className="data-table"><thead><tr><th>Workbook</th><th>Mode</th><th>Created</th><th>Records</th><th>Status</th><th /></tr></thead><tbody>{history.data.items.map((job) => <tr key={job.job_id}><td>{job.filename}<small className="record-page-ref">{job.job_id.slice(0, 8)}</small></td><td>{job.mode}</td><td>{new Date(job.created_at).toLocaleString()}</td><td>{job.summary.included_count ?? 0} included · {job.summary.excluded_total ?? 0} excluded</td><td><StatusPill status={job.status} /></td><td>{job.has_download ? <a className="icon-button" href={api.exportDownload(job.job_id)} aria-label={`Download ${job.filename}`}><Download size={15} /></a> : job.status === 'failed' ? <button className="button button-small button-quiet" onClick={() => retry.mutate(job.job_id)}>Retry</button> : null}</td></tr>)}</tbody></table></div> : <EmptyState title="No exports yet">Completed exports remain available to authorized project members.</EmptyState>}
      </section>
    </>}
  </>
}
