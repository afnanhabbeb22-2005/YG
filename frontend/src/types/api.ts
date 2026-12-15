export type Role = 'administrator' | 'project_manager' | 'reviewer' | 'viewer'
export type Permission = string

export interface User {
  id: string
  email: string
  global_role: 'administrator' | 'user'
  is_active: boolean
  created_at: string
}
export interface ProjectAccess {
  project_id: string
  project_name: string
  role: Role
  permissions: Permission[]
}
export interface MeResponse {
  user: User
  permissions: Permission[]
  projects: ProjectAccess[]
}
export interface Project {
  id: string
  name: string
  description: string | null
  client_name: string | null
  languages: string[]
  document_type: string | null
  status: string
  created_at: string
}
export interface DocumentItem {
  id: string
  project_id: string
  original_filename: string
  file_type: string
  file_size: number
  total_pages: number
  detected_language: string | null
  status: string
  created_at: string
}
export interface Page {
  id: string
  document_id: string
  page_number: number
  image_path: string
  processed_image_path: string | null
  detected_language: string | null
  detected_script: string | null
  text_type: string | null
  raw_text: string | null
  status: string
  quality_assessment: Record<string, unknown> | null
  preprocessing_profile: string | null
  quality_assessed_at: string | null
}
export interface RecognitionResult {
  id: string
  page_id: string
  job_id: string
  language: string
  text_mode: string
  status: string
  text: string
  selected_engine: string | null
  model_id: string | null
  engine_version: string | null
  confidence: number | null
  geometry: number[] | null
  raw_predictions: unknown[]
  review_required: boolean
  routing_reason: string
  processing_seconds: number
  created_at: string | null
  comparison: Record<string, unknown> | null
}
export interface ProcessingJob {
  job_id: string
  document_id?: string
  template_id?: string | null
  status: string
  progress: number
  current_stage: string | null
  error_message: string | null
  created_at: string | null
  started_at?: string | null
  completed_at: string | null
  result_count?: number
}
export interface BulkBatch {
  batch_id: string
  project_id: string
  status: string
  progress: number
  upload_progress: number
  processing_progress: number
  expected_file_count: number
  expected_total_size: number
  uploaded_count: number
  failed_count: number
  duplicate_count: number
  processed_count: number
  failed_processing_count: number
  error_message: string | null
  extraction_template_id: string | null
  extraction_template_version: number | null
  client_template_id: string | null
  summary: Record<string, unknown>
  created_at: string
  updated_at: string
  completed_at: string | null
}
export interface BulkBatchItem {
  item_id: string
  manifest_index: number
  original_filename: string
  checksum_sha256: string | null
  file_size: number | null
  document_id: string | null
  status: string
  duplicate_decision: string | null
  duplicate_of_document_id: string | null
  processing_status: string
  recognition_job_id: string | null
  extraction_job_id: string | null
  error_message: string | null
}
export interface BulkMonitor {
  batch: BulkBatch
  counts: Record<string, number>
  review_records: Array<{ result_id: string; document_id: string; record_index: number; review_status: string }>
  stage_counts: Record<string, number>
  worker: {
    claimed: boolean
    claim_expires_at: string | null
    queue_depth: number | null
    worker_available: boolean | null
  }
  performance: {
    elapsed_seconds: number | null
    documents_per_minute: number | null
    estimated_remaining_seconds: number | null
  }
  resources: {
    cpu_percent: number | null
    ram_percent: number | null
    ram_available_gb: number | null
    process_rss_mb: number | null
    disk_free_gb: number | null
    gpu_percent: number | null
    vram_percent: number | null
    vram_used_mb: number | null
    vram_total_mb: number | null
    throttled: boolean
    telemetry_available: Record<string, boolean>
  }
  recent_errors: Array<{ item_id: string; manifest_index: number; error: string | null; stage: string; retry_count: number }>
}
export interface FieldDefinition {
  field_id: string
  display_name: string
  description?: string
  data_type: 'string' | 'integer' | 'decimal' | 'boolean' | 'date' | 'list' | 'object'
  required: boolean
  instructions?: string
  constraints: Record<string, unknown>
  cardinality?: 'one' | 'many'
  output_format?: string | null
  fields?: FieldDefinition[]
  items?: FieldDefinition | null
}
export interface FieldSchema {
  schema_version: number
  instructions: string
  fields: FieldDefinition[]
}
export interface Guideline {
  id: string
  project_id: string
  title: string
  original_filename: string | null
  storage_path: string | null
  guideline_text: string | null
  parsed_rules: Record<string, unknown>
  version: number
  is_active: boolean
  checksum_sha256: string | null
  source_metadata: { extension?: string; bytes?: number; warnings?: string[]; locations?: unknown[] }
  created_at: string
}
export interface Template {
  id: string
  project_id: string
  guideline_id: string | null
  name: string
  description: string | null
  field_schema: FieldSchema
  version: number
  output_language: string
  is_approved: boolean
  created_at: string
}
export interface Evidence {
  source_id: string
  recognition_result_id?: string
  document_id?: string
  page_id: string
  page_number: number
  quote: string
  geometry?: number[] | number[][] | null
  polygon?: number[][] | null
  coordinate_space?: string | null
  image_dimensions?: number[] | null
  granularity?: 'page' | 'region' | 'line' | string
  source_pointer?: string | null
  engine?: string | null
  model_id?: string | null
  engine_version?: string | null
}
export interface FieldReview {
  status: string
  value?: unknown
  notes?: string | null
  evidence?: Evidence[]
  candidate_index?: number | null
  reviewed_at?: string
}
export interface ResultField {
  raw_value: unknown
  normalized_value: unknown
  status: string
  issues?: string[]
  evidence?: Evidence[]
  candidates?: Array<{ raw_value: unknown; normalized_value?: unknown; evidence?: Evidence[]; source?: string }>
  human_verified?: boolean
  review?: FieldReview
}
export interface ExtractionResult {
  id: string
  job_id: string
  document_id: string
  template_id: string
  template_version: number
  record_index: number
  fields: Record<string, ResultField>
  human_verified: boolean
  model_provider: string
  model_name: string | null
  model_error: string | null
  review_status: string
  version: number
  created_at: string
  validation_results: Record<string, unknown> | null
}
export interface Paged<T> {
  items: T[]
  page: number
  page_size: number
  total: number
}
export interface AuditEvent {
  id: string
  action: string
  reviewer_identity: string | null
  reviewer_user_id: string | null
  field_id: string | null
  previous_value: unknown
  new_value: unknown
  previous_status: string | null
  new_status: string | null
  notes: string | null
  evidence: Evidence[]
  created_at: string
}
export interface ProjectSummary {
  project_id: string
  document_count: number
  records_by_review_status: Record<string, number>
  jobs_by_type_and_status: Record<string, number>
  failed_jobs: number
}
export interface Membership {
  project_id: string
  user_id: string
  email: string
  is_active: boolean
  role: Role
  permissions: string[]
}
export interface ExportColumn {
  field_path: string
  label: string
  data_type: FieldDefinition['data_type']
  required: boolean
  column_index?: number | null
}
export interface ClientWorkbookTemplate {
  id: string
  project_id: string
  original_filename: string
  worksheet_names: string[]
  mapping_config: Record<string, unknown> | null
  mapping_approved: boolean
  created_at: string
}
export interface ExportJob {
  job_id: string
  project_id: string
  mode: 'verified' | 'draft'
  status: string
  progress: number
  error_message: string | null
  summary: { included_count?: number; excluded_total?: number; excluded_by_review_status?: Record<string, number> }
  filename: string
  has_download: boolean
  created_at: string
  completed_at: string | null
}
