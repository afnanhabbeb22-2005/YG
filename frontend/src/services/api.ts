import type {
  AuditEvent, DocumentItem, ExtractionResult, FieldDefinition, FieldSchema, Guideline,
  MeResponse, Membership, Page, Paged, ProcessingJob, Project, ProjectSummary,
  RecognitionResult, Template, User, ClientWorkbookTemplate, ExportJob,
  BulkBatch, BulkBatchItem, BulkMonitor,
} from '../types/api'

const CSRF_KEY = 'archive.csrf'
let csrfToken = typeof sessionStorage === 'undefined' ? '' : sessionStorage.getItem(CSRF_KEY) ?? ''

export function setCsrfToken(token: string) {
  csrfToken = token
  if (typeof sessionStorage !== 'undefined') {
    if (token) sessionStorage.setItem(CSRF_KEY, token)
    else sessionStorage.removeItem(CSRF_KEY)
  }
}

export class ApiError extends Error {
  constructor(readonly status: number, message: string, readonly detail?: unknown) {
    super(message)
    this.name = 'ApiError'
  }
}

async function parseResponse<T>(response: Response): Promise<T> {
  const contentType = response.headers.get('content-type') ?? ''
  const body: unknown = contentType.includes('application/json') ? await response.json() : await response.text()
  if (!response.ok) {
    const object = body && typeof body === 'object' ? body as { detail?: unknown; message?: string } : undefined
    const detail = object?.detail ?? body
    const message = typeof detail === 'string' ? detail : object?.message ?? `Request failed (${response.status})`
    if (response.status === 401 && typeof window !== 'undefined') window.dispatchEvent(new Event('archive:session-expired'))
    throw new ApiError(response.status, message, detail)
  }
  return body as T
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const method = (options.method ?? 'GET').toUpperCase()
  const headers = new Headers(options.headers)
  headers.set('Accept', 'application/json')
  if (options.body && !(options.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method) && csrfToken) headers.set('X-CSRF-Token', csrfToken)
  const response = await fetch(path, { ...options, headers, credentials: 'include' })
  return parseResponse<T>(response)
}

const json = (method: string, value?: unknown): RequestInit => ({
  method,
  ...(value === undefined ? {} : { body: JSON.stringify(value) }),
})

export const api = {
  login: async (email: string, password: string) => {
    const result = await request<{ user: User; csrf_token: string; expires_at: string }>(
      '/api/auth/login', json('POST', { email, password }),
    )
    setCsrfToken(result.csrf_token)
    return result
  },
  me: () => request<MeResponse>('/api/auth/me'),
  logout: async () => {
    try { await request<{ ok: boolean }>('/api/auth/logout', json('POST')) }
    finally { setCsrfToken('') }
  },
  projects: () => request<Project[]>('/api/projects'),
  createProject: (body: Pick<Project, 'name' | 'languages'> & Partial<Pick<Project, 'description' | 'client_name' | 'document_type'>>) =>
    request<Project>('/api/projects', json('POST', body)),
  project: (id: string) => request<Project>(`/api/projects/${encodeURIComponent(id)}`),
  updateProject: (id: string, body: Partial<Project>) => request<Project>(`/api/projects/${encodeURIComponent(id)}`, json('PATCH', body)),
  summary: (id: string) => request<ProjectSummary>(`/api/projects/${encodeURIComponent(id)}/workflow-summary`),
  documents: (projectId: string) => request<DocumentItem[]>(`/api/documents?project_id=${encodeURIComponent(projectId)}`),
  document: (id: string) => request<DocumentItem>(`/api/documents/${encodeURIComponent(id)}`),
  uploadDocument: (projectId: string, file: File, onProgress: (ratio: number) => void) =>
    upload('/api/documents/upload', { project_id: projectId, file }, onProgress),
  createBulkBatch: (projectId: string, body: Record<string, unknown>) =>
    request<BulkBatch>(`/api/projects/${encodeURIComponent(projectId)}/bulk-batches`, json('POST', body)),
  bulkBatches: (projectId: string) =>
    request<{ items: BulkBatch[]; page: number; page_size: number; total: number }>(`/api/projects/${encodeURIComponent(projectId)}/bulk-batches`),
  bulkBatch: (batchId: string) =>
    request<BulkBatch>(`/api/bulk-batches/${encodeURIComponent(batchId)}`),
  bulkItems: (batchId: string, page = 1, pageSize = 100) =>
    request<{ items: BulkBatchItem[]; page: number; page_size: number; total: number }>(`/api/bulk-batches/${encodeURIComponent(batchId)}/items?page=${page}&page_size=${pageSize}`),
  uploadBulkFile: (batchId: string, manifestIndex: number, file: File, duplicateDecision: 'record_duplicate' | 'allow_duplicate', onProgress: (ratio: number) => void) =>
    upload<{ id: string; status: string; batch_id: string }>(`/api/bulk-batches/${encodeURIComponent(batchId)}/files`, {
      manifest_index: String(manifestIndex),
      duplicate_decision: duplicateDecision,
      file,
    }, onProgress),
  startBulkBatch: (batchId: string) =>
    request<BulkBatch>(`/api/bulk-batches/${encodeURIComponent(batchId)}/start`, json('POST')),
  cancelBulkBatch: (batchId: string) =>
    request<BulkBatch>(`/api/bulk-batches/${encodeURIComponent(batchId)}/cancel`, json('POST')),
  retryBulkBatch: (batchId: string) =>
    request<BulkBatch>(`/api/bulk-batches/${encodeURIComponent(batchId)}/retry`, json('POST')),
  retryBulkItem: (batchId: string, itemId: string) =>
    request<{ item_id: string; status: string; processing_status: string }>(
      `/api/bulk-batches/${encodeURIComponent(batchId)}/items/${encodeURIComponent(itemId)}/retry`, json('POST')),
  cancelBulkItem: (batchId: string, itemId: string) =>
    request<{ item_id: string; processing_status: string; processing_stage: string }>(`/api/bulk-batches/${encodeURIComponent(batchId)}/items/${encodeURIComponent(itemId)}/cancel`, json('POST')),
  bulkMonitor: (batchId: string) =>
    request<BulkMonitor>(`/api/bulk-batches/${encodeURIComponent(batchId)}/monitor`),
  renderDocument: (id: string) => request<{ document_id: string; total_pages: number; pages: Page[] }>(
    `/api/documents/${encodeURIComponent(id)}/render`, json('POST')),
  pages: (documentId: string) => request<Page[]>(`/api/documents/${encodeURIComponent(documentId)}/pages`),
  variants: (pageId: string) => request<{ variants: Record<string, { image_url: string }> }>(`/api/pages/${encodeURIComponent(pageId)}/variants`),
  recognition: (documentId: string) => request<RecognitionResult[]>(`/api/documents/${encodeURIComponent(documentId)}/recognition`),
  recognize: (documentId: string, config: { language: 'fr' | 'es' | 'it'; text_mode: 'printed' | 'handwritten'; quality: 'clear' | 'degraded'; batch_size: number; preprocessing_profile?: 'clean_print' | 'degraded_print' | 'historical_handwritten' | 'low_contrast' | 'uneven_illumination' | 'structured_register' }) =>
    request<ProcessingJob>(`/api/documents/${encodeURIComponent(documentId)}/recognize`, json('POST', config)),
  assessPageQuality: (pageId: string) =>
    request<{ page_id: string; quality_assessment: Record<string, unknown>; recommended_profile: string; preprocessing_profile: string }>(
      `/api/pages/${encodeURIComponent(pageId)}/quality`, json('POST')),
  pageQuality: (pageId: string) =>
    request<{ page_id: string; quality_assessment: Record<string, unknown>; preprocessing_profile: string | null; quality_assessed_at: string | null }>(
      `/api/pages/${encodeURIComponent(pageId)}/quality`),
  recognitionComparison: (documentId: string) =>
    request<{ document_id: string; pages: Array<{ recognition_result_id: string; page_id: string; selected_engine: string | null; selected_text: string; comparison: Record<string, unknown> | null }> }>(
      `/api/documents/${encodeURIComponent(documentId)}/recognition/comparison`),
  job: (id: string) => request<ProcessingJob>(`/api/jobs/${encodeURIComponent(id)}`),
  resumeJob: (id: string) => request<ProcessingJob>(`/api/jobs/${encodeURIComponent(id)}/resume`, json('POST')),
  cancelJob: (id: string) => request<ProcessingJob>(`/api/jobs/${encodeURIComponent(id)}`, json('DELETE')),
  guidelines: (projectId: string) => request<Guideline[]>(`/api/projects/${encodeURIComponent(projectId)}/guidelines`),
  guideline: (id: string) => request<Guideline>(`/api/guidelines/${encodeURIComponent(id)}`),
  uploadGuideline: (projectId: string, title: string, file: File, onProgress: (ratio: number) => void) =>
    upload(`/api/projects/${encodeURIComponent(projectId)}/guidelines/upload`, { title, file }, onProgress),
  createGuideline: (projectId: string, title: string, guideline_text: string) =>
    request<Guideline>(`/api/projects/${encodeURIComponent(projectId)}/guidelines`, json('POST', { title, guideline_text })),
  interpretGuideline: (guideline_id: string, template_name: string) =>
    request<{ guideline_id: string; guideline_version: number; template_name: string; field_schema: FieldSchema; approved: false }>(
      '/api/guidelines/interpret', json('POST', { guideline_id, template_name })),
  templates: (projectId: string) => request<Template[]>(`/api/projects/${encodeURIComponent(projectId)}/templates`),
  createTemplate: (projectId: string, name: string, guideline_id: string | null, field_schema: FieldSchema) =>
    request<Template>(`/api/projects/${encodeURIComponent(projectId)}/templates`, json('POST', {
      name, guideline_id, field_schema, output_language: 'original',
    })),
  approveTemplate: (id: string) => request<Template>(`/api/templates/${encodeURIComponent(id)}/approve`, json('POST')),
  queueExtraction: (documentId: string, templateId: string) =>
    request<ProcessingJob>(`/api/documents/${encodeURIComponent(documentId)}/templates/${encodeURIComponent(templateId)}/extract`, json('POST', {})),
  records: (projectId: string, params: URLSearchParams) =>
    request<Paged<ExtractionResult>>(`/api/projects/${encodeURIComponent(projectId)}/records?${params}`),
  extractionResults: (jobId: string) => request<ExtractionResult[]>(`/api/extraction-jobs/${encodeURIComponent(jobId)}/results`),
  result: (id: string) => request<ExtractionResult>(`/api/extraction-results/${encodeURIComponent(id)}`),
  reviewField: (resultId: string, fieldId: string, body: Record<string, unknown>) =>
    request<{ result_id: string; field_id: string; field: ExtractionResult['fields'][string]; review_status: string; version: number }>(
      `/api/extraction-results/${encodeURIComponent(resultId)}/fields/${encodeURIComponent(fieldId)}/review`, json('POST', body)),
  reviewRecord: (resultId: string, body: Record<string, unknown>) =>
    request<{ result_id: string; review_status: string; human_verified: boolean; version: number }>(
      `/api/extraction-results/${encodeURIComponent(resultId)}/review`, json('POST', body)),
  audit: (projectId: string, resultId: string) => request<{ items: AuditEvent[]; total: number }>(
    `/api/projects/${encodeURIComponent(projectId)}/audit-events?result_id=${encodeURIComponent(resultId)}`),
  users: () => request<User[]>('/api/auth/users'),
  createUser: (email: string, password: string) => request<User>('/api/auth/users', json('POST', { email, password })),
  activateUser: (id: string, is_active: boolean) => request<User>(`/api/auth/users/${encodeURIComponent(id)}/activation`, json('PATCH', { is_active })),
  memberships: (projectId: string) => request<Membership[]>(`/api/auth/projects/${encodeURIComponent(projectId)}/memberships`),
  clientExportTemplates: (projectId: string) => request<ClientWorkbookTemplate[]>(`/api/projects/${encodeURIComponent(projectId)}/export-templates`),
  uploadExportTemplate: (projectId: string, file: File) => upload<ClientWorkbookTemplate>(`/api/projects/${encodeURIComponent(projectId)}/export-templates/upload`, { file }, () => {}),
  exportTemplateHeaders: (templateId: string, worksheet: string, headerRow: number, extractionTemplateId: string) =>
    request<{ worksheet: string; header_row: number; headers: Array<{ column_index: number; column_letter: string; header: string }>; suggestions: Array<{ column_index: number; header: string; suggestion: string | null; suggestion_approved: false }>; suggestions_approved: false }>(
      `/api/export-templates/${encodeURIComponent(templateId)}/headers?worksheet=${encodeURIComponent(worksheet)}&header_row=${headerRow}&extraction_template_id=${encodeURIComponent(extractionTemplateId)}`),
  clientExportTemplateOriginal: (templateId: string) => `/api/export-templates/${encodeURIComponent(templateId)}/original`,
  saveExportMapping: (templateId: string, body: Record<string, unknown>) =>
    request<{ id: string; mapping_config: Record<string, unknown>; mapping_approved: true }>(`/api/export-templates/${encodeURIComponent(templateId)}/mapping`, json('PUT', body)),
  createExport: (projectId: string, body: Record<string, unknown>) =>
    request<ExportJob>(`/api/projects/${encodeURIComponent(projectId)}/exports`, json('POST', body)),
  exportJob: (jobId: string) => request<ExportJob>(`/api/exports/${encodeURIComponent(jobId)}`),
  exportHistory: (projectId: string) => request<Paged<ExportJob>>(`/api/projects/${encodeURIComponent(projectId)}/exports`),
  retryExport: (jobId: string) => request<ExportJob>(`/api/exports/${encodeURIComponent(jobId)}/retry`, json('POST')),
  exportDownload: (jobId: string) => `/api/exports/${encodeURIComponent(jobId)}/download`,
  setMembership: (projectId: string, userId: string, role: string) => request<Membership>(
    `/api/auth/projects/${encodeURIComponent(projectId)}/memberships/${encodeURIComponent(userId)}`, json('PUT', { role })),
  deleteMembership: (projectId: string, userId: string) => request<void>(
    `/api/auth/projects/${encodeURIComponent(projectId)}/memberships/${encodeURIComponent(userId)}`, json('DELETE')),
  documentImage: (pageId: string) => `/api/pages/${encodeURIComponent(pageId)}/image`,
  guidelineOriginal: (guidelineId: string) => `/api/guidelines/${encodeURIComponent(guidelineId)}/download`,
}

type UploadResponse = { id: string; original_filename?: string }
function upload<T extends UploadResponse>(path: string, fields: Record<string, string | File>, onProgress: (ratio: number) => void): Promise<T> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', path)
    xhr.withCredentials = true
    xhr.setRequestHeader('Accept', 'application/json')
    if (csrfToken) xhr.setRequestHeader('X-CSRF-Token', csrfToken)
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress(event.loaded / event.total)
    }
    xhr.onerror = () => reject(new ApiError(0, 'Network error during upload'))
    xhr.onload = () => {
      let body: unknown
      try { body = JSON.parse(xhr.responseText) } catch { body = xhr.responseText }
      if (xhr.status >= 200 && xhr.status < 300) resolve(body as T)
      else {
        if (xhr.status === 401) window.dispatchEvent(new Event('archive:session-expired'))
        const object = body && typeof body === 'object' ? body as { detail?: unknown } : undefined
        const detail = object?.detail ?? body
        reject(new ApiError(xhr.status, typeof detail === 'string' ? detail : `Upload failed (${xhr.status})`, detail))
      }
    }
    const form = new FormData()
    for (const [key, value] of Object.entries(fields)) form.append(key, value)
    xhr.send(form)
  })
}

export function definitionForLocator(fields: FieldDefinition[], locator: string): FieldDefinition | undefined {
  const repeated = locator.match(/^([A-Za-z][A-Za-z0-9_.-]*)\[(\d+)\]\.([A-Za-z][A-Za-z0-9_.-]*)$/)
  if (repeated) {
    const root = fields.find((field) => field.field_id === repeated[1])
    const item = root?.items
    return item?.fields?.find((field) => field.field_id === repeated[3])
  }
  const find = (items: FieldDefinition[]): FieldDefinition | undefined => {
    for (const field of items) {
      if (field.field_id === locator) return field
      const nested = find(field.fields ?? [])
      if (nested) return nested
      if (field.items) {
        if (field.items.field_id === locator) return field.items
        const itemChild = find(field.items.fields ?? [])
        if (itemChild) return itemChild
      }
    }
    return undefined
  }
  return find(fields)
}
