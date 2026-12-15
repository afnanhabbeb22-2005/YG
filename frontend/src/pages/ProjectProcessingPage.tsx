import { ChangeEvent, useEffect, useMemo, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  ArrowRight, Check, CircleHelp, Download, FileSpreadsheet, FileText, FolderOpen,
  Play, RefreshCw, UploadCloud,
} from 'lucide-react'
import { Link, useParams } from 'react-router-dom'
import { useAuth } from '../auth/AuthProvider'
import { PageHeading, StatusPill } from '../components/Primitives'
import { useProjectScope } from '../layouts/AppLayout'
import { useToast } from '../components/Toast'
import { api } from '../services/api'
import type {
  BulkBatch, BulkBatchItem, ClientWorkbookTemplate, ExportColumn, FieldDefinition, FieldSchema,
} from '../types/api'

const DOCUMENT_EXTENSIONS = new Set(['pdf', 'jpg', 'jpeg', 'png', 'tif', 'tiff', 'webp'])
const MAX_FILE_BYTES = 100 * 1024 * 1024
const MAX_BATCH_FILES = 2000
const MAX_BATCH_BYTES = 20_000 * 1024 * 1024

type HeaderMapping = { column_index: number; header: string; field_path: string }

export function schemaColumns(fields: FieldDefinition[], prefix = ''): ExportColumn[] {
  return fields.flatMap((field) => {
    const path = prefix ? `${prefix}.${field.field_id}` : field.field_id
    if (field.data_type === 'object') return schemaColumns(field.fields ?? [], path)
    if (field.data_type === 'list' && field.items?.data_type === 'object') {
      return schemaColumns(field.items.fields ?? [], `${path}[]`)
    }
    return [{
      field_path: path,
      label: field.display_name,
      data_type: field.data_type,
      required: field.required,
    }]
  })
}

function fileKey(file: File) {
  const path = (file as File & { webkitRelativePath?: string }).webkitRelativePath
  return `${path || file.name}:${file.size}:${file.lastModified}`
}

export function ProjectProcessingPage() {
  const { projectId = '' } = useParams<{ projectId: string }>()
  const { project, setProjectId, canProject } = useProjectScope()
  const { isAdmin } = useAuth()
  const notify = useToast()
  const queryClient = useQueryClient()
  const documentInput = useRef<HTMLInputElement>(null)
  const folderInput = useRef<HTMLInputElement>(null)
  const [files, setFiles] = useState<File[]>([])
  const [fileProgress, setFileProgress] = useState<Record<number, { status: string; progress: number; error?: string }>>({})
  const [uploadedIndexes, setUploadedIndexes] = useState<number[]>([])
  const [canUploadToBatch, setCanUploadToBatch] = useState(false)
  const [allowDuplicates, setAllowDuplicates] = useState(false)
  const [language, setLanguage] = useState<'fr' | 'es' | 'it'>('fr')
  const [textMode, setTextMode] = useState<'printed' | 'handwritten'>('printed')
  const [quality, setQuality] = useState<'clear' | 'degraded'>('clear')
  const [guidelineId, setGuidelineId] = useState('')
  const [guidelineTitle, setGuidelineTitle] = useState('')
  const [templateName, setTemplateName] = useState('')
  const [proposal, setProposal] = useState<FieldSchema | null>(null)
  const [templateId, setTemplateId] = useState('')
  const [workbookId, setWorkbookId] = useState('')
  const [worksheet, setWorksheet] = useState('')
  const [headerRow, setHeaderRow] = useState(1)
  const [startRow, setStartRow] = useState(2)
  const [inspectWorkbook, setInspectWorkbook] = useState(false)
  const [mappingDraft, setMappingDraft] = useState<HeaderMapping[]>([])
  const [batchId, setBatchId] = useState('')
  const [exportMode, setExportMode] = useState<'draft' | 'verified'>('draft')
  const [exportFilename, setExportFilename] = useState('client-records.xlsx')
  const [exportJobId, setExportJobId] = useState('')

  const canUpload = isAdmin || canProject('document.upload')
  const canManageGuidelines = isAdmin || canProject('guideline.manage')
  const canExport = isAdmin || canProject('export.create')
  const canStart = canUpload && canManageGuidelines
    && (isAdmin || canProject('recognition.run')) && (isAdmin || canProject('extraction.run'))

  const guidelinesQuery = useQuery({
    queryKey: ['guidelines', projectId], queryFn: () => api.guidelines(projectId), enabled: !!projectId,
  })
  const templatesQuery = useQuery({
    queryKey: ['templates', projectId], queryFn: () => api.templates(projectId), enabled: !!projectId,
  })
  const workbookQuery = useQuery({
    queryKey: ['client-export-templates', projectId], queryFn: () => api.clientExportTemplates(projectId),
    enabled: !!projectId && canExport,
  })
  const batchHistory = useQuery({
    queryKey: ['bulk-batches', projectId], queryFn: () => api.bulkBatches(projectId), enabled: !!projectId,
  })
  const guideline = (guidelinesQuery.data ?? []).find((item) => item.id === guidelineId)
  const template = (templatesQuery.data ?? []).find((item) => item.id === templateId)
  const approvedTemplates = (templatesQuery.data ?? []).filter((item) => item.is_approved)
  const workbook = (workbookQuery.data ?? []).find((item) => item.id === workbookId)
  const savedMapping = workbook?.mapping_config as {
    extraction_template_id?: string; extraction_template_version?: number; worksheet?: string;
  } | null
  const mappingReady = !!workbook?.mapping_approved
    && savedMapping?.extraction_template_id === templateId
    && savedMapping?.extraction_template_version === template?.version
  const availableColumns = useMemo(
    () => schemaColumns(proposal?.fields ?? template?.field_schema.fields ?? []),
    [proposal, template?.id, template?.version],
  )

  useEffect(() => {
    if (projectId && project?.id !== projectId) setProjectId(projectId)
  }, [projectId, project?.id])
  useEffect(() => {
    const preferred = project?.languages.find((item) => ['fr', 'es', 'it'].includes(item))
    if (preferred) setLanguage(preferred as 'fr' | 'es' | 'it')
  }, [project?.id])
  useEffect(() => {
    if (!guidelineId && guidelinesQuery.data?.length) setGuidelineId(guidelinesQuery.data[0].id)
  }, [guidelinesQuery.data, guidelineId])
  useEffect(() => {
    if (folderInput.current) folderInput.current.setAttribute('webkitdirectory', '')
  }, [])

  const selectedBatch = (batchHistory.data?.items ?? []).find((item) => item.batch_id === batchId)
  const batchQuery = useQuery({
    queryKey: ['bulk-batch', batchId], queryFn: () => api.bulkBatch(batchId), enabled: !!batchId,
    refetchInterval: (query) => ['queued', 'processing', 'running', 'cancel_requested']
      .includes(query.state.data?.status ?? selectedBatch?.status ?? '') ? 2500 : false,
  })
  const activeBatch: BulkBatch | undefined = batchQuery.data ?? selectedBatch
  useEffect(() => {
    if (!batchQuery.data) return
    if (batchQuery.data.extraction_template_id) setTemplateId(batchQuery.data.extraction_template_id)
    if (batchQuery.data.client_template_id) setWorkbookId(batchQuery.data.client_template_id)
  }, [batchQuery.data?.batch_id])
  const monitorQuery = useQuery({
    queryKey: ['bulk-monitor', batchId], queryFn: () => api.bulkMonitor(batchId), enabled: !!batchId,
    refetchInterval: (query) => ['queued', 'processing', 'running', 'cancel_requested']
      .includes(query.state.data?.batch.status ?? activeBatch?.status ?? '') ? 3000 : false,
  })
  const itemsQuery = useQuery({
    queryKey: ['bulk-items', batchId], queryFn: () => api.bulkItems(batchId, 1, 100),
    enabled: !!batchId, refetchInterval: () => ['queued', 'processing', 'running', 'cancel_requested']
      .includes(monitorQuery.data?.batch.status ?? activeBatch?.status ?? '') ? 3000 : false,
  })
  const headerQuery = useQuery({
    queryKey: ['export-template-headers', workbookId, worksheet, headerRow, templateId],
    queryFn: () => api.exportTemplateHeaders(workbookId, worksheet, headerRow, templateId),
    enabled: inspectWorkbook && !!workbookId && !!worksheet && !!templateId,
  })
  const exportQuery = useQuery({
    queryKey: ['export-job', exportJobId], queryFn: () => api.exportJob(exportJobId),
    enabled: !!exportJobId,
    refetchInterval: (query) => ['queued', 'running'].includes(query.state.data?.status ?? '') ? 2000 : false,
  })

  useEffect(() => {
    const suggestions = headerQuery.data?.suggestions
    if (suggestions) setMappingDraft(suggestions.map((item) => ({
      column_index: item.column_index,
      header: item.header,
      field_path: item.suggestion ?? '',
    })))
  }, [headerQuery.dataUpdatedAt])

  const addFiles = (selected: FileList | File[]) => {
    const merged = new Map([...files, ...Array.from(selected)].map((file) => [fileKey(file), file]))
    const candidates = [...merged.values()]
    const invalid = candidates.filter((file) => {
      const extension = file.name.split('.').pop()?.toLowerCase() ?? ''
      return !DOCUMENT_EXTENSIONS.has(extension) || file.size > MAX_FILE_BYTES || file.size === 0
    })
    const valid = candidates.filter((file) => !invalid.includes(file))
    if (invalid.length) notify(`${invalid.length} unsupported or oversized document file(s) were omitted.`, 'error')
    if (valid.length > MAX_BATCH_FILES) {
      notify(`A batch can contain at most ${MAX_BATCH_FILES.toLocaleString()} files.`, 'error')
      return
    }
    const total = valid.reduce((sum, file) => sum + file.size, 0)
    if (total > MAX_BATCH_BYTES) {
      notify('The combined upload size exceeds the configured 20,000 MB batch limit.', 'error')
      return
    }
    setFiles(valid)
    setFileProgress({})
    setUploadedIndexes([])
    setCanUploadToBatch(true)
    setBatchId('')
  }

  const uploadGuideline = useMutation({
    mutationFn: ({ file, title }: { file: File; title: string }) =>
      api.uploadGuideline(projectId, title || file.name.replace(/\.[^.]+$/, ''), file, () => {}),
    onSuccess: async (result) => {
      setGuidelineId(result.id)
      setProposal(null)
      await queryClient.invalidateQueries({ queryKey: ['guidelines', projectId] })
      notify('Guideline uploaded and retained in project history.', 'success')
    },
    onError: (error) => notify(error.message, 'error'),
  })
  const interpretGuideline = useMutation({
    mutationFn: () => api.interpretGuideline(guidelineId, templateName.trim() || `${guideline?.title ?? 'Client'} extraction schema`),
    onSuccess: (result) => {
      setProposal(result.field_schema)
      setTemplateName(result.template_name)
      setTemplateId('')
      setInspectWorkbook(false)
      notify('Guideline interpretation is ready for review; it is not approved.', 'info')
    },
    onError: (error) => notify(error.message, 'error'),
  })
  const confirmSchema = useMutation({
    mutationFn: async () => {
      if (!proposal || !guidelineId) throw new Error('Interpret and review a guideline before approving its schema.')
      const draft = await api.createTemplate(projectId, templateName.trim(), guidelineId, proposal)
      setTemplateId(draft.id)
      await queryClient.invalidateQueries({ queryKey: ['templates', projectId] })
      return api.approveTemplate(draft.id)
    },
    onSuccess: async (approved) => {
      setTemplateId(approved.id)
      setProposal(null)
      setInspectWorkbook(false)
      await queryClient.invalidateQueries({ queryKey: ['templates', projectId] })
      notify(`Extraction schema v${approved.version} explicitly approved.`, 'success')
    },
    onError: (error) => {
      void queryClient.invalidateQueries({ queryKey: ['templates', projectId] })
      notify(error.message, 'error')
    },
  })
  const uploadWorkbook = useMutation({
    mutationFn: (file: File) => api.uploadExportTemplate(projectId, file),
    onSuccess: async (result) => {
      setWorkbookId(result.id)
      setWorksheet(result.worksheet_names[0] ?? '')
      setHeaderRow(1)
      setStartRow(2)
      setInspectWorkbook(false)
      await queryClient.invalidateQueries({ queryKey: ['client-export-templates', projectId] })
      notify('Original XLSX retained; inspect and explicitly approve its mapping.', 'success')
    },
    onError: (error) => notify(error.message, 'error'),
  })
  const saveMapping = useMutation({
    mutationFn: () => {
      const selected = mappingDraft.filter((item) => item.field_path)
      const fieldsByPath = new Map(availableColumns.map((column) => [column.field_path, column]))
      return api.saveExportMapping(workbookId, {
        extraction_template_id: templateId,
        worksheet,
        header_row: headerRow,
        start_row: startRow,
        columns: selected.map((item) => ({
          ...fieldsByPath.get(item.field_path),
          field_path: item.field_path,
          label: item.header || fieldsByPath.get(item.field_path)?.label || item.field_path,
          column_index: item.column_index,
        })),
        blank_values: 'blank',
        include_issues: false,
        include_evidence: false,
        include_summary: false,
      })
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['client-export-templates', projectId] })
      notify('Workbook mapping explicitly approved.', 'success')
    },
    onError: (error) => notify(error.message, 'error'),
  })
  const queueExport = useMutation({
    mutationFn: async () => {
      const counts = monitorQuery.data?.counts
      const failed = (counts?.upload_failed ?? 0) + (counts?.failed ?? 0) + (counts?.cancelled ?? 0)
      const total = counts?.total ?? activeBatch?.expected_file_count ?? 0
      const included = counts?.completed ?? 0
      const duplicates = counts?.duplicates ?? 0
      const excluded = Math.max(total - included, 0)
      const partial = Math.max(total - included - duplicates, 0) > 0
      if (partial && !window.confirm(
        `This is a partial batch: ${included} of ${total} documents completed; ${excluded} will be excluded (${failed} failed or cancelled; ${duplicates} duplicates). Continue with an explicitly partial export?`,
      )) return null
      return api.createExport(projectId, {
        mode: exportMode,
        extraction_template_id: activeBatch?.extraction_template_id,
        client_template_id: activeBatch?.client_template_id,
        batch_id: batchId,
        allow_partial: partial,
        output_filename: exportFilename,
        blank_values: 'blank',
        include_issues: false,
        include_evidence: false,
        include_summary: false,
      })
    },
    onSuccess: (job) => {
      if (!job) return
      setExportJobId(job.job_id)
      notify('Batch export queued using the approved client workbook mapping.', 'success')
    },
    onError: (error) => notify(error.message, 'error'),
  })

  const mappingByField = new Map<string, number>()
  const mappingConflicts: string[] = []
  for (const item of mappingDraft) {
    if (!item.field_path) continue
    if (mappingByField.has(item.field_path)) mappingConflicts.push(`${item.field_path} is assigned to multiple columns`)
    else mappingByField.set(item.field_path, item.column_index)
  }
  const requiredUnmapped = availableColumns.filter((column) => column.required && !mappingByField.has(column.field_path))
  const optionalUnmapped = availableColumns.filter((column) => !mappingByField.has(column.field_path))
  const terminal = !!activeBatch && ['completed', 'failed', 'cancelled'].includes(activeBatch.status)
  const batchProgress = monitorQuery.data
  const counts = batchProgress?.counts
  const hasFiles = files.length > 0
  const savedBatchConfig = activeBatch?.summary.configuration_snapshot as {
    client_workbook?: { id?: string; mapping_config?: Record<string, unknown> | null };
  } | undefined
  const batchConfigured = activeBatch
    ? !!activeBatch.extraction_template_id && (
      !activeBatch.client_template_id
      || (savedBatchConfig?.client_workbook?.id === activeBatch.client_template_id
        && !!savedBatchConfig.client_workbook.mapping_config)
      || mappingReady
    )
    : !!template?.is_approved && mappingReady && !!workbookId
  const canRunBatch = canStart && canExport && batchConfigured
    && ((canUploadToBatch && hasFiles) || (!!activeBatch?.uploaded_count && !canUploadToBatch))
    && !['completed', 'cancelled'].includes(activeBatch?.status ?? '')
    && !['queued', 'processing', 'running', 'cancel_requested'].includes(activeBatch?.status ?? '')

  const changeTemplate = (id: string) => {
    setTemplateId(id)
    setProposal(null)
    setInspectWorkbook(false)
    setMappingDraft([])
    const selected = templatesQuery.data?.find((item) => item.id === id)
    if (selected?.guideline_id) setGuidelineId(selected.guideline_id)
  }
  const changeWorkbook = (item: ClientWorkbookTemplate | undefined) => {
    setWorkbookId(item?.id ?? '')
    setWorksheet(item?.worksheet_names[0] ?? '')
    setHeaderRow(1)
    setStartRow(2)
    setInspectWorkbook(false)
    setMappingDraft([])
  }
  const uploadSelectedDocuments = async (batch: BulkBatch) => {
    const alreadyUploaded = new Set(uploadedIndexes)
    let next = 0
    const pending = files.map((_, index) => index).filter((index) => !alreadyUploaded.has(index))
    setFileProgress((current) => Object.fromEntries(pending.map((index) => [
      index, current[index]?.status === 'failed' ? current[index] : { status: 'queued', progress: 0 },
    ])))
    const workers = Array.from({ length: Math.min(3, pending.length) }, async () => {
      while (next < pending.length) {
        const index = pending[next++]
        const file = files[index]
        setFileProgress((current) => ({ ...current, [index]: { status: 'uploading', progress: 0 } }))
        try {
          const result = await api.uploadBulkFile(
            batch.batch_id, index, file, allowDuplicates ? 'allow_duplicate' : 'record_duplicate',
            (progress) => setFileProgress((current) => ({
              ...current, [index]: { status: 'uploading', progress },
            })),
          )
          alreadyUploaded.add(index)
          setUploadedIndexes([...alreadyUploaded])
          setFileProgress((current) => ({
            ...current, [index]: { status: result.status === 'duplicate' ? 'duplicate' : 'uploaded', progress: 1 },
          }))
        } catch (error) {
          setFileProgress((current) => ({
            ...current, [index]: {
              status: 'failed',
              progress: 0,
              error: error instanceof Error ? error.message : 'Upload failed.',
            },
          }))
        }
      }
    })
    await Promise.all(workers)
    if (alreadyUploaded.size < files.length) {
      notify('Some uploads failed. Review the file errors and press Start Processing to retry them.', 'error')
      return null
    }
    return api.bulkBatch(batch.batch_id)
  }
  const startProcessing = async () => {
    try {
      let batch = activeBatch
      if (canUploadToBatch && hasFiles) {
        if (!batch) {
          batch = await api.createBulkBatch(projectId, {
            expected_file_count: files.length,
            expected_total_size: files.reduce((total, file) => total + file.size, 0),
            extraction_template_id: templateId,
            extraction_template_version: template?.version,
            client_template_id: workbookId,
            recognition_config: {
              language, text_mode: textMode, quality, batch_size: 1,
            },
          })
          setBatchId(batch.batch_id)
        }
        const refreshed = await uploadSelectedDocuments(batch)
        if (!refreshed) return
        batch = refreshed
      }
      if (!batch) throw new Error('Select source documents or an existing batch before starting.')
      const queued = await api.startBulkBatch(batch.batch_id)
      setBatchId(queued.batch_id)
      setCanUploadToBatch(false)
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['bulk-batches', projectId] }),
        queryClient.invalidateQueries({ queryKey: ['bulk-batch', queued.batch_id] }),
        queryClient.invalidateQueries({ queryKey: ['bulk-monitor', queued.batch_id] }),
      ])
      notify('Batch queued for local recognition and guideline-based extraction.', 'success')
    } catch (error) {
      notify(error instanceof Error ? error.message : 'Could not start this batch.', 'error')
    }
  }
  const chooseBatch = (id: string) => {
    setBatchId(id)
    setFiles([])
    setFileProgress({})
    setUploadedIndexes([])
    setCanUploadToBatch(false)
    setExportJobId('')
  }
  const uploadGuidelineFile = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    if (!/\.(pdf|docx|txt|json)$/i.test(file.name)) {
      notify('Guidelines must be PDF, DOCX, TXT, or JSON.', 'error')
      return
    }
    uploadGuideline.mutate({ file, title: guidelineTitle.trim() })
  }
  const uploadWorkbookFile = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    if (!file.name.toLowerCase().endsWith('.xlsx') || file.size > 20 * 1024 * 1024) {
      notify('Choose an XLSX workbook no larger than 20 MB.', 'error')
      return
    }
    uploadWorkbook.mutate(file)
  }

  return <>
    <PageHeading eyebrow="Project workflow / client deliverable" title="Process documents"
      description="Supply the archive sources, client instructions, and workbook together. Review and approve the dynamic extraction schema and output mapping before processing."
      action={<Link className="button button-secondary button-small" to="/projects">Create or select project</Link>} />
    {!projectId ? <div className="callout-warning">Choose a project to start a client workflow.</div> : <>
      <div className="workflow-input-grid">
        <section className="surface workflow-input-card">
          <div className="workflow-step"><span>01</span><div><h2>Historical documents</h2><p>Select images, PDFs, TIFFs, or a folder.</p></div></div>
          <input ref={documentInput} type="file" multiple accept=".pdf,.jpg,.jpeg,.png,.tif,.tiff,.webp" hidden
            onChange={(event) => { if (event.target.files) addFiles(event.target.files); event.target.value = '' }} />
          <input ref={folderInput} type="file" multiple accept=".pdf,.jpg,.jpeg,.png,.tif,.tiff,.webp" hidden
            onChange={(event) => { if (event.target.files) addFiles(event.target.files); event.target.value = '' }} />
          <div className="workflow-file-actions">
            <button className="button button-secondary button-small" disabled={!canUpload} onClick={() => documentInput.current?.click()}><UploadCloud size={15} />Choose files</button>
            <button className="button button-quiet button-small" disabled={!canUpload} onClick={() => folderInput.current?.click()}><FolderOpen size={15} />Choose folder</button>
          </div>
          <p className="field-hint">Up to 2,000 files · 100 MB each · 20,000 MB per batch. Existing server-side limits apply.</p>
          {files.length > 0 && <div className="workflow-file-summary"><b>{files.length.toLocaleString()} selected · {uploadedIndexes.length} uploaded</b><span>{(files.reduce((sum, file) => sum + file.size, 0) / (1024 * 1024)).toFixed(1)} MB total</span></div>}
          {Object.entries(fileProgress).slice(0, 20).map(([index, item]) => <div className="upload-row workflow-upload-row" key={index}>
            <FileText size={14} /><span>{files[Number(index)]?.name ?? `File ${Number(index) + 1}`}</span>
            <div className="upload-progress"><i style={{ width: `${Math.round(item.progress * 100)}%` }} /></div>
            <small>{item.status === 'uploading' ? `${Math.round(item.progress * 100)}%` : item.status}</small>
            {item.error && <em>{item.error}</em>}
          </div>)}
          {files.length > 0 && <label className="bulk-option"><input type="checkbox" checked={allowDuplicates} onChange={(event) => setAllowDuplicates(event.target.checked)} />Keep project duplicates as separate documents</label>}
        </section>

        <section className="surface workflow-input-card">
          <div className="workflow-step"><span>02</span><div><h2>Extraction guidelines</h2><p>Keep source instructions linked to the approved schema.</p></div></div>
          <label className="field-label">Project guideline
            <select value={guidelineId} onChange={(event) => { setGuidelineId(event.target.value); setProposal(null); setTemplateId('') }}>
              <option value="">Select a saved guideline</option>
              {(guidelinesQuery.data ?? []).map((item) => <option key={item.id} value={item.id}>{item.title} · v{item.version}</option>)}
            </select>
          </label>
          <label className="field-label">Guideline title<input value={guidelineTitle} maxLength={255} onChange={(event) => setGuidelineTitle(event.target.value)} placeholder="Optional version title" /></label>
          <label className={`guideline-file-picker workflow-picker ${!canManageGuidelines ? 'workflow-picker-disabled' : ''}`}>
            <input type="file" accept=".pdf,.docx,.txt,.json" disabled={!canManageGuidelines || uploadGuideline.isPending} onChange={uploadGuidelineFile} />
            <UploadCloud size={16} /><span><b>{uploadGuideline.isPending ? 'Uploading…' : 'Upload guideline'}</b><small>PDF · DOCX · TXT · JSON</small></span>
          </label>
          {guideline && <div className="workflow-file-summary"><b>{guideline.original_filename ?? guideline.title}</b><span>Version {guideline.version} · retained</span></div>}
          {!canManageGuidelines && <p className="field-hint">Your role can view but cannot manage project guidelines.</p>}
        </section>

        <section className="surface workflow-input-card">
          <div className="workflow-step"><span>03</span><div><h2>Client Excel template</h2><p>Choose the workbook that will be populated.</p></div></div>
          <label className="field-label">Saved workbook
            <select value={workbookId} onChange={(event) => changeWorkbook((workbookQuery.data ?? []).find((item) => item.id === event.target.value))}>
              <option value="">Upload a client workbook</option>
              {(workbookQuery.data ?? []).map((item) => <option key={item.id} value={item.id}>{item.original_filename}{item.mapping_approved ? ' · mapping saved' : ' · mapping needed'}</option>)}
            </select>
          </label>
          <label className={`guideline-file-picker workflow-picker ${!canExport ? 'workflow-picker-disabled' : ''}`}>
            <input type="file" accept=".xlsx" disabled={!canExport || uploadWorkbook.isPending} onChange={uploadWorkbookFile} />
            <FileSpreadsheet size={16} /><span><b>{uploadWorkbook.isPending ? 'Validating…' : 'Upload XLSX template'}</b><small>20 MB maximum · original is kept separately</small></span>
          </label>
          {workbook && <div className="workflow-file-summary"><b>{workbook.original_filename}</b><span>{workbook.worksheet_names.length} worksheet(s) · {mappingReady ? 'mapping approved' : 'mapping required'}</span></div>}
          {workbook && <p className="field-hint">The output is a separate copy. Supported sheet names, styles, widths, merged cells, and trusted formulas are retained; mapped formula or merged destinations cannot be overwritten. Macros, pivots, slicers, and some drawings/extensions are unsupported. The original workbook remains available unchanged.</p>}
          {!canExport && <p className="field-hint">Your role cannot upload workbooks or create exports.</p>}
        </section>
      </div>

      <section className="surface workflow-setup">
        <div className="section-heading"><span className="export-step">04</span><div><h2>Review extraction schema and workbook mapping</h2><p>Interpretation is a proposal; only an explicitly approved template can be processed.</p></div></div>
        <div className="workflow-setup-grid">
          <div className="workflow-schema">
            <label className="field-label">Approved extraction template
              <select value={templateId} onChange={(event) => changeTemplate(event.target.value)}>
                <option value="">Choose an existing template or interpret the guideline</option>
                {approvedTemplates.map((item) => <option key={item.id} value={item.id}>{item.name} · v{item.version}</option>)}
              </select>
            </label>
            {proposal && <div className="workflow-proposal">
              <div className="callout-warning"><CircleHelp size={15} />Proposal only. Review all fields and preserve the original guideline before approval.</div>
              <label className="field-label">Schema name<input value={templateName} maxLength={255} onChange={(event) => setTemplateName(event.target.value)} /></label>
              <p><b>Schema instructions:</b> {proposal.instructions || 'No additional schema-level instructions.'}</p>
              <div className="workflow-fields">{schemaColumns(proposal.fields).map((field) => <div key={field.field_path}>
                <b>{field.label}</b><code>{field.field_path}</code><small>{field.data_type}{field.required ? ' · required' : ' · optional'}</small>
              </div>)}</div>
              <details><summary>View interpreted schema JSON</summary><pre>{JSON.stringify(proposal, null, 2)}</pre></details>
              <div className="workflow-confirm"><button className="button button-primary button-small"
                disabled={!canManageGuidelines || !templateName.trim() || confirmSchema.isPending || !proposal.fields.length}
                onClick={() => {
                  if (window.confirm('Confirm this dynamic schema and explicitly approve it for extraction?')) confirmSchema.mutate()
                }}><Check size={14} />{confirmSchema.isPending ? 'Approving…' : 'Confirm schema & approve'}</button>
                <Link className="text-link" to={`/projects/${projectId}/guidelines`}>Open advanced guideline studio<ArrowRight size={14} /></Link>
              </div>
            </div>}
            {!proposal && guideline && !template?.is_approved && <div className="workflow-inline-action">
              <button className="button button-secondary button-small" disabled={!canManageGuidelines || interpretGuideline.isPending}
                onClick={() => interpretGuideline.mutate()}><Check size={14} />{interpretGuideline.isPending ? 'Interpreting locally…' : 'Interpret selected guideline'}</button>
              <Link className="text-link" to={`/projects/${projectId}/guidelines`}>Open guideline studio<ArrowRight size={14} /></Link>
            </div>}
            {template?.is_approved && <div className="callout-success">
              <Check size={15} />Approved schema v{template.version}; linked to {
                (guidelinesQuery.data ?? []).find((item) => item.id === template.guideline_id)?.title ?? 'its saved guideline version'
              }.
            </div>}
            {guideline && <details className="workflow-source-guideline">
              <summary>Original guideline instructions</summary>
              <p>{guideline.guideline_text || 'The original structured guideline is retained and linked to this schema.'}</p>
            </details>}
          </div>

          <div className="workflow-mapping">
            <label className="field-label">Workbook worksheet
              <select value={worksheet} disabled={!workbook} onChange={(event) => { setWorksheet(event.target.value); setInspectWorkbook(false) }}>
                {(workbook?.worksheet_names ?? []).map((name) => <option key={name} value={name}>{name}</option>)}
              </select>
            </label>
            <div className="workflow-row-fields">
              <label className="field-label">Header row<input type="number" min={1} max={500} value={headerRow} onChange={(event) => { setHeaderRow(Number(event.target.value)); setInspectWorkbook(false) }} /></label>
              <label className="field-label">First data row<input type="number" min={2} value={startRow} onChange={(event) => setStartRow(Number(event.target.value))} /></label>
            </div>
            {mappingReady && <div className="callout-success"><Check size={15} />Approved mapping matches schema v{template?.version} and worksheet “{savedMapping?.worksheet}”.</div>}
            {!mappingReady && <button className="button button-secondary button-small" disabled={!canExport || !template?.is_approved || !workbook || !worksheet}
              onClick={() => setInspectWorkbook(true)}><RefreshCw size={14} />Inspect headers & suggest mappings</button>}
            {headerQuery.isError && <div className="callout-warning" role="alert">{headerQuery.error.message}</div>}
            {headerQuery.data && !mappingReady && <>
              <p className="field-hint">Suggestions are not approved. Unmatched columns stay unmapped; review conflicts and map every required field.</p>
              <div className="mapping-table workflow-mapping-table">{mappingDraft.map((item) => <div className="mapping-row" key={item.column_index}>
                <b>{item.header || `Column ${item.column_index}`}</b>
                <select aria-label={`Map column ${item.header || item.column_index}`} value={item.field_path}
                  onChange={(event) => setMappingDraft((current) => current.map((row) => row.column_index === item.column_index
                    ? { ...row, field_path: event.target.value } : row))}>
                  <option value="">Do not map</option>
                  {availableColumns.map((column) => <option key={column.field_path} value={column.field_path}>{column.label} · {column.field_path}</option>)}
                </select>
              </div>)}</div>
              <div className="workflow-unmatched">
                <span>Unmatched columns: {mappingDraft.filter((item) => !item.field_path).length}</span>
                <span>Unmatched fields: {optionalUnmapped.length}{optionalUnmapped.length > 0 ? ` (${optionalUnmapped.map((item) => item.field_path).join(', ')})` : ''}</span>
              </div>
              {mappingConflicts.length > 0 && <div className="callout-warning" role="alert">Conflicting mapping: {mappingConflicts.join('; ')}.</div>}
              {requiredUnmapped.length > 0 && <div className="callout-warning" role="alert">Required fields must be mapped: {requiredUnmapped.map((item) => item.field_path).join(', ')}.</div>}
              <button className="button button-primary button-small" disabled={!canExport || saveMapping.isPending
                || !mappingDraft.some((item) => item.field_path) || requiredUnmapped.length > 0 || mappingConflicts.length > 0}
                onClick={() => saveMapping.mutate()}><Check size={14} />Confirm & approve mapping</button>
            </>}
            {workbook && !template?.is_approved && <p className="field-hint">Approve an extraction schema before mapping workbook columns.</p>}
          </div>
        </div>
      </section>

      <section className="surface workflow-run">
        <div className="section-heading"><span className="export-step">05</span><div><h2>Start, monitor, and export</h2><p>The batch captures the approved guideline, extraction schema, and workbook mapping versions.</p></div></div>
        <div className="workflow-run-controls">
          <label className="field-label">Existing project batch
            <select value={batchId} onChange={(event) => chooseBatch(event.target.value)}>
              <option value="">New batch from selected documents</option>
              {(batchHistory.data?.items ?? []).map((item) => <option key={item.batch_id} value={item.batch_id}>
                {item.batch_id.slice(0, 8)} · {item.status} · {item.processed_count}/{item.uploaded_count}
              </option>)}
            </select>
          </label>
          <div className="workflow-recognition-controls">
            <label className="field-label">Language<select value={language} onChange={(event) => setLanguage(event.target.value as 'fr' | 'es' | 'it')}>
              {(project?.languages.filter((item) => ['fr', 'es', 'it'].includes(item)) ?? ['fr', 'es', 'it']).map((item) =>
                <option key={item} value={item}>{({ fr: 'French', es: 'Spanish', it: 'Italian' } as Record<string, string>)[item]}</option>)}
            </select></label>
            <label className="field-label">Text type<select value={textMode} onChange={(event) => setTextMode(event.target.value as 'printed' | 'handwritten')}>
              <option value="printed">Printed</option><option value="handwritten">Handwritten</option>
            </select></label>
            <label className="field-label">Quality<select value={quality} onChange={(event) => setQuality(event.target.value as 'clear' | 'degraded')}>
              <option value="clear">Clear</option><option value="degraded">Degraded</option>
            </select></label>
          </div>
          {textMode === 'handwritten' && <div className="callout-warning">Handwriting processing requires a secure baseline-segmentation file. This UI does not create one; the batch worker will report unsupported segmentation rather than infer it.</div>}
          <button className="button button-primary" disabled={!canRunBatch} onClick={() => void startProcessing()}>
            <Play size={15} />{activeBatch && ['queued', 'processing', 'running'].includes(activeBatch.status) ? 'Processing…' : 'Start Processing'}
          </button>
          {!batchConfigured && <p className="field-hint">Select an approved extraction schema and an approved mapping for the chosen XLSX before starting.</p>}
          {!hasFiles && !activeBatch?.uploaded_count && <p className="field-hint">Select source documents above to create a batch.</p>}
        </div>

        {batchId && activeBatch && <div className="workflow-batch-panel">
          <div className="workflow-batch-heading"><div><span className="eyebrow">BATCH STATUS</span><h3>{activeBatch.batch_id.slice(0, 8)} · {activeBatch.status}</h3></div><StatusPill status={activeBatch.status} /></div>
          {batchProgress && <div className="bulk-monitor workflow-monitor">
            <div><b>Total documents</b><span>{counts?.total ?? activeBatch.expected_file_count}</span></div>
            <div><b>Uploaded</b><span>{counts?.uploaded ?? activeBatch.uploaded_count}</span></div>
            <div><b>Queued</b><span>{counts?.queued ?? 0}</span></div>
            <div><b>Processing</b><span>{counts?.processing ?? 0}</span></div>
            <div><b>Completed</b><span>{counts?.completed ?? activeBatch.processed_count}</span></div>
            <div><b>Failed</b><span>{(counts?.failed ?? 0) + (counts?.upload_failed ?? 0)}</span></div>
            <div><b>Duplicates</b><span>{counts?.duplicates ?? activeBatch.duplicate_count}</span></div>
            <div><b>Extracted records</b><span>{counts?.extracted_records ?? '—'}</span></div>
            <div><b>Needs review</b><span>{counts?.records_requiring_review ?? '—'}</span></div>
            <div><b>Current stages</b><span>{Object.entries(batchProgress.stage_counts).filter(([, count]) => count > 0).map(([stage, count]) => `${stage}: ${count}`).join(' · ') || '—'}</span></div>
            <div><b>Documents/min</b><span>{batchProgress.performance.documents_per_minute?.toFixed(1) ?? 'Unavailable'}</span></div>
            <div><b>Remaining</b><span>{batchProgress.performance.estimated_remaining_seconds === null ? 'Unavailable' : `${batchProgress.performance.estimated_remaining_seconds}s`}</span></div>
          </div>}
          {activeBatch.error_message && <div className="callout-warning" role="alert">{activeBatch.error_message}</div>}
          {batchProgress?.review_records.length ? <div className="workflow-review-links">
            <b>Records requiring attention</b>{batchProgress.review_records.slice(0, 5).map((record) =>
              <Link key={record.result_id} to={`/verify/${record.result_id}`}>Record {record.record_index + 1} · {record.review_status}<ArrowRight size={13} /></Link>)}
            <Link to={`/projects/${projectId}/records`}>Open record explorer<ArrowRight size={13} /></Link>
          </div> : null}
          <div className="row-actions">
            {canStart && ['queued', 'processing', 'running', 'cancel_requested'].includes(activeBatch.status) &&
              <button className="button button-quiet button-small" onClick={async () => {
                try { await api.cancelBulkBatch(batchId); await queryClient.invalidateQueries({ queryKey: ['bulk-batch', batchId] }) }
                catch (error) { notify(error instanceof Error ? error.message : 'Could not cancel batch.', 'error') }
              }}>Cancel batch</button>}
            {canStart && ['failed', 'cancelled'].includes(activeBatch.status) &&
              <button className="button button-secondary button-small" onClick={async () => {
                try { await api.retryBulkBatch(batchId); await queryClient.invalidateQueries({ queryKey: ['bulk-batch', batchId] }) }
                catch (error) { notify(error instanceof Error ? error.message : 'Could not retry batch.', 'error') }
              }}><RefreshCw size={14} />Retry failed documents</button>}
          </div>
          {itemsQuery.data?.items.some((item) => item.error_message || item.processing_status === 'processing') &&
            <div className="workflow-item-list">{itemsQuery.data.items.filter((item) => item.error_message || item.processing_status === 'processing').slice(0, 20).map((item) =>
              <BatchItem key={item.item_id} item={item} batchId={batchId} canOperate={canStart}
                onChanged={() => {
                  void queryClient.invalidateQueries({ queryKey: ['bulk-items', batchId] })
                  void queryClient.invalidateQueries({ queryKey: ['bulk-monitor', batchId] })
                }} />)}</div>}
        </div>}

        {terminal && activeBatch && canExport && <div className="workflow-export">
          <div><span className="eyebrow">CLIENT WORKBOOK EXPORT</span><h3>Download the populated template</h3>
            <p>{counts?.completed ?? activeBatch.processed_count} completed · {(counts?.upload_failed ?? 0) + (counts?.failed ?? 0)} failed · {counts?.duplicates ?? activeBatch.duplicate_count} duplicates</p></div>
          <div className="workflow-export-options">
            <label className="field-label">Export mode<select value={exportMode} onChange={(event) => setExportMode(event.target.value as 'draft' | 'verified')}>
              <option value="draft">Draft — machine results, not human verified</option><option value="verified">Verified — human-approved values only</option>
            </select></label>
            <label className="field-label">Output filename<input value={exportFilename} maxLength={255} onChange={(event) => setExportFilename(event.target.value)} /></label>
          </div>
          {exportMode === 'draft' && <div className="callout-warning">Draft workbook values are machine-extracted and have not necessarily been human verified.</div>}
          {Math.max((counts?.total ?? 0) - (counts?.completed ?? 0) - (counts?.duplicates ?? 0), 0) > 0 &&
            <div className="callout-warning">Partial result: {counts?.completed ?? 0} completed of {counts?.total ?? 0}; {
              Math.max((counts?.total ?? 0) - (counts?.completed ?? 0), 0)
            } will be excluded ({(counts?.failed ?? 0) + (counts?.upload_failed ?? 0) + (counts?.cancelled ?? 0)} failed or cancelled; {counts?.duplicates ?? 0} duplicates). Start export asks for explicit confirmation.</div>}
          <button className="button button-primary button-small" disabled={queueExport.isPending || !activeBatch.extraction_template_id || !activeBatch.client_template_id}
            onClick={() => queueExport.mutate()}><FileSpreadsheet size={15} />{queueExport.isPending ? 'Queueing workbook…' : 'Generate client workbook'}</button>
          {exportQuery.data && <div className="workflow-export-job"><StatusPill status={exportQuery.data.status} />
            <span>{exportQuery.data.summary.included_count ?? 0} records included · {exportQuery.data.summary.excluded_total ?? 0} excluded</span>
            {exportQuery.data.error_message && <span className="form-error-text">{exportQuery.data.error_message}</span>}
            {exportQuery.data.has_download && <a className="button button-secondary button-small" href={api.exportDownload(exportQuery.data.job_id)}><Download size={14} />Download XLSX</a>}
          </div>}
        </div>}
      </section>
    </>}
  </>
}

function BatchItem({ item, batchId, canOperate, onChanged }: {
  item: BulkBatchItem; batchId: string; canOperate: boolean; onChanged: () => void;
}) {
  const notify = useToast()
  const [busy, setBusy] = useState(false)
  const operate = async (action: 'retry' | 'cancel') => {
    setBusy(true)
    try {
      if (action === 'retry') await api.retryBulkItem(batchId, item.item_id)
      else await api.cancelBulkItem(batchId, item.item_id)
      onChanged()
      notify(action === 'retry' ? 'Document retry queued.' : 'Document cancellation requested.', 'success')
    } catch (error) {
      notify(error instanceof Error ? error.message : 'Document action failed.', 'error')
    } finally { setBusy(false) }
  }
  return <div className="workflow-item-row">
    <FileText size={14} /><span>{item.original_filename}</span><small>{item.processing_status} · {item.error_message ?? item.status}</small>
    {canOperate && item.processing_status === 'failed' && <button className="button button-quiet button-small" disabled={busy} onClick={() => void operate('retry')}>Retry</button>}
    {canOperate && item.processing_status === 'processing' && <button className="button button-quiet button-small" disabled={busy} onClick={() => void operate('cancel')}>Cancel</button>}
  </div>
}
