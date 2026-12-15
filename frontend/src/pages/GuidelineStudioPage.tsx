import { ChangeEvent, FormEvent, useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Braces, Check, ChevronRight, CircleHelp, Download, FileText, Plus, Sparkles, UploadCloud } from 'lucide-react'
import { useParams } from 'react-router-dom'
import { api } from '../services/api'
import { useAuth } from '../auth/AuthProvider'
import { useProjectScope } from '../layouts/AppLayout'
import { EmptyState, ErrorState, LoadingBlock, PageHeading, StatusPill } from '../components/Primitives'
import { useToast } from '../components/Toast'
import type { FieldDefinition, FieldSchema, Guideline } from '../types/api'

const fileTypes = '.pdf,.docx,.txt,.json'
const emptySchema = (): FieldSchema => ({ schema_version: 1, instructions: '', fields: [] })
function blankField(kind: FieldDefinition['data_type'] = 'string', fieldId = `field_${crypto.randomUUID().replaceAll('-', '').slice(0, 8)}`): FieldDefinition {
  return { field_id: fieldId, display_name: 'New field', description: '', data_type: kind, required: false,
    instructions: '', constraints: {}, cardinality: 'one', output_format: null, fields: [], items: null }
}

export function GuidelineStudioPage() {
  const { projectId = '' } = useParams<{ projectId: string }>()
  const { project, setProjectId, canProject } = useProjectScope(); const { isAdmin } = useAuth()
  const queryClient = useQueryClient(); const notify = useToast()
  const [selectedGuidelineId, setSelectedGuidelineId] = useState('')
  const [schema, setSchema] = useState<FieldSchema>(emptySchema())
  const [templateName, setTemplateName] = useState('')
  const [guidelineTitle, setGuidelineTitle] = useState('')
  const [plainText, setPlainText] = useState('')
  const [activeTemplateId, setActiveTemplateId] = useState('')
  const [interpretation, setInterpretation] = useState(false)
  const [uploadProgress, setUploadProgress] = useState<number | null>(null)
  const [advanced, setAdvanced] = useState(false)
  const [advancedError, setAdvancedError] = useState('')
  const [advancedDraft, setAdvancedDraft] = useState('')

  const guidelines = useQuery({ queryKey: ['guidelines', projectId], queryFn: () => api.guidelines(projectId), enabled: !!projectId })
  const templates = useQuery({ queryKey: ['templates', projectId], queryFn: () => api.templates(projectId), enabled: !!projectId })
  const selectedQuery = useQuery({ queryKey: ['guideline', selectedGuidelineId], queryFn: () => api.guideline(selectedGuidelineId), enabled: !!selectedGuidelineId })
  const canManage = isAdmin || canProject('guideline.manage')
  useEffect(() => { if (projectId && project?.id !== projectId) setProjectId(projectId) }, [projectId, project?.id])
  useEffect(() => { if (!selectedGuidelineId && guidelines.data?.length) setSelectedGuidelineId(guidelines.data[0].id) }, [guidelines.data, selectedGuidelineId])

  const refresh = async () => { await queryClient.invalidateQueries({ queryKey: ['guidelines', projectId] }); await queryClient.invalidateQueries({ queryKey: ['templates', projectId] }) }
  const upload = useMutation({ mutationFn: async (file: File) => {
    setUploadProgress(0)
    const result = await api.uploadGuideline(projectId, guidelineTitle.trim() || file.name.replace(/\.[^.]+$/, ''), file, setUploadProgress)
    return result
  }, onSuccess: async (guideline) => { setSelectedGuidelineId(guideline.id); setGuidelineTitle(''); await refresh(); notify('Guideline uploaded and retained as a new version.', 'success') },
    onError: (error) => notify(error.message, 'error'), onSettled: () => setUploadProgress(null) })
  const createText = useMutation({ mutationFn: () => api.createGuideline(projectId, guidelineTitle.trim(), plainText), onSuccess: async (row) => {
    setSelectedGuidelineId(row.id); setGuidelineTitle(''); setPlainText(''); await refresh(); notify('Guideline version created.', 'success')
  }, onError: (error) => notify(error.message, 'error') })
  const interpret = useMutation({ mutationFn: () => api.interpretGuideline(selectedGuidelineId, templateName.trim() || 'Untitled extraction schema'),
    onSuccess: (proposal) => { setSchema(proposal.field_schema); setTemplateName(proposal.template_name); setActiveTemplateId(''); setInterpretation(true); notify('Schema proposal is ready for review. It has not been approved.', 'info') },
    onError: (error) => notify(error.message, 'error') })
  const createTemplate = useMutation({ mutationFn: () => api.createTemplate(projectId, templateName.trim() || 'Untitled schema', selectedGuidelineId || null, schema), onSuccess: async (row) => {
    setActiveTemplateId(row.id); setInterpretation(false); await queryClient.invalidateQueries({ queryKey: ['templates', projectId] }); notify('Unapproved template saved. Review it before approval.', 'success')
  }, onError: (error) => notify(error.message, 'error') })
  const approve = useMutation({ mutationFn: api.approveTemplate, onSuccess: async (row) => {
    await queryClient.invalidateQueries({ queryKey: ['templates', projectId] }); setActiveTemplateId(row.id); notify('Template explicitly approved.', 'success')
  }, onError: (error) => notify(error.message, 'error') })

  const onFile = (event: ChangeEvent<HTMLInputElement>) => { const file = event.target.files?.[0]; if (file) upload.mutate(file); event.target.value = '' }
  const activeTemplate = (templates.data ?? []).find((item) => item.id === activeTemplateId)
  const currentGuideline = selectedQuery.data
  const validation = schemaValidation(schema)

  return <>
    <PageHeading eyebrow="Project workspace / schema design" title="Guideline studio" description="Turn archive instructions into a reviewed, versioned extraction schema. Local interpretation is a proposal, never an approval." />
    <div className="guideline-layout">
      <aside className="guideline-rail">
        <section className="surface guideline-upload-card">
          <span className="eyebrow">SOURCE MATERIAL</span><h2>Add a guideline</h2>
          <label className="field-label">Version title<input value={guidelineTitle} maxLength={255} onChange={(event) => setGuidelineTitle(event.target.value)} placeholder="e.g. Parish register rules" /></label>
          <label className="guideline-file-picker"><input type="file" accept={fileTypes} onChange={onFile} disabled={!canManage || upload.isPending} />
            <UploadCloud size={17} /><span><b>Upload file</b><small>PDF · DOCX · TXT · JSON</small></span></label>
          {uploadProgress !== null && <div className="upload-progress full-progress"><i style={{ width: `${Math.round(uploadProgress * 100)}%` }} /></div>}
          {!canManage && <p className="field-hint">Your project role can view guidelines but cannot change them.</p>}
        </section>
        {canManage && <details className="surface plain-guideline-form"><summary>Create plain-text version</summary><form onSubmit={(event: FormEvent) => { event.preventDefault(); createText.mutate() }}>
          <textarea rows={5} value={plainText} onChange={(event) => setPlainText(event.target.value)} placeholder="Enter project-specific transcription or extraction instructions." />
          <button className="button button-secondary button-block" disabled={!guidelineTitle.trim() || !plainText.trim() || createText.isPending}><Plus size={15} />Create version</button>
        </form></details>}
        <div className="rail-section-heading"><span className="eyebrow">GUIDELINE HISTORY</span><span>{guidelines.data?.length ?? 0}</span></div>
        {guidelines.isLoading ? <LoadingBlock rows={3} /> : guidelines.isError ? <ErrorState error={guidelines.error} onRetry={() => void guidelines.refetch()} />
          : guidelines.data?.length ? <div className="guideline-version-list">{guidelines.data.map((item) => <GuidelineVersion key={item.id} item={item} active={item.id === selectedGuidelineId} onSelect={() => setSelectedGuidelineId(item.id)} />)}</div>
            : <EmptyState title="No guidelines yet">Add source instructions to begin schema work.</EmptyState>}
        <div className="rail-section-heading rail-templates-heading"><span className="eyebrow">TEMPLATES</span><span>{templates.data?.length ?? 0}</span></div>
        {templates.isLoading ? <LoadingBlock rows={2} /> : <div className="template-list">{(templates.data ?? []).map((item) => <button key={item.id} className={`template-list-row ${item.id === activeTemplateId ? 'template-selected' : ''}`} onClick={() => { setActiveTemplateId(item.id); setSchema(item.field_schema); setTemplateName(item.name); setInterpretation(false) }}>
          <span className="template-symbol"><Braces size={15} /></span><span><b>{item.name}</b><small>v{item.version} · {item.field_schema.fields.length} fields</small></span><StatusPill status={item.is_approved ? 'approved' : 'draft'} /></button>)}</div>}
      </aside>

      <div className="guideline-main-column">
        <section className="surface guideline-source-panel">
          {currentGuideline ? <>
            <div className="guideline-source-head"><span className="file-glyph"><FileText size={18} /></span><div><span className="eyebrow">VERSION {currentGuideline.version} · {currentGuideline.is_active ? 'CURRENT' : 'ARCHIVED'}</span><h2>{currentGuideline.title}</h2><p>{currentGuideline.original_filename || 'Plain text'} · {new Date(currentGuideline.created_at).toLocaleDateString()}</p></div>
              <a className="button button-quiet button-small" href={api.guidelineOriginal(currentGuideline.id)} target="_blank" rel="noreferrer"><Download size={14} />Original</a></div>
            {currentGuideline.source_metadata.warnings?.length ? <div className="callout-warning">{currentGuideline.source_metadata.warnings.map((warning) => <p key={warning}>{warning}</p>)}</div> : null}
            <div className="guideline-text-preview">{currentGuideline.guideline_text ? <pre>{currentGuideline.guideline_text}</pre> : <p className="muted">This structured guideline contains schema rules rather than extracted prose.</p>}</div>
            {currentGuideline.original_filename?.toLowerCase().endsWith('.pdf') && <details className="original-preview"><summary>View original PDF</summary><iframe title={`Original PDF: ${currentGuideline.original_filename}`} src={api.guidelineOriginal(currentGuideline.id)} />
              <p className="field-hint">The original is served through the authorized API endpoint.</p></details>}
            <div className="guideline-source-meta"><span>SHA-256 <code>{currentGuideline.checksum_sha256 ?? 'Not available'}</code></span><span>{currentGuideline.source_metadata.bytes?.toLocaleString() ?? 0} bytes</span></div>
          </> : <EmptyState title="Choose a guideline version">Extracted content and its source metadata appear here.</EmptyState>}
        </section>

        <section className="schema-workbench surface">
          <div className="schema-workbench-head"><div><span className="eyebrow">DYNAMIC EXTRACTION DESIGN</span><h2>Schema workbench</h2><p>Field requirements remain specific to this project’s instructions.</p></div>
            {canManage && <button className="button button-secondary" disabled={!selectedGuidelineId || interpret.isPending} onClick={() => interpret.mutate()}><Sparkles size={16} />{interpret.isPending ? 'Interpreting locally…' : 'Interpret guideline'}</button>}
          </div>
          {interpretation && <div className="callout-info"><CircleHelp size={16} /><span>Machine-generated proposal. Review all fields and constraints; it is not approved for extraction.</span></div>}
          {activeTemplate && <div className={activeTemplate.is_approved ? 'callout-success' : 'callout-warning'}>{activeTemplate.is_approved ? 'This template version is approved for extraction.' : 'This template is a saved draft. It cannot be used until explicitly approved.'}</div>}
          <div className="schema-name-row"><label className="field-label">Template name<input disabled={!canManage || !!activeTemplate?.is_approved} value={templateName} onChange={(event) => setTemplateName(event.target.value)} placeholder="e.g. Baptism record fields" /></label>
            <label className="field-label">Schema instructions<input disabled={!canManage || !!activeTemplate?.is_approved} value={schema.instructions} onChange={(event) => setSchema((current) => ({ ...current, instructions: event.target.value }))} placeholder="Optional scope and source rules" /></label></div>
          <div className="field-editor-toolbar"><div><b>Fields</b><span>{schema.fields.length} top-level definitions</span></div><div className="row-actions">
            <button className="button button-quiet button-small" onClick={() => { setAdvanced((value) => !value); setAdvancedDraft(JSON.stringify(schema, null, 2)); setAdvancedError('') }}><Braces size={14} />{advanced ? 'Visual editor' : 'Advanced JSON'}</button>
            {canManage && !activeTemplate?.is_approved && <button className="button button-secondary button-small" onClick={() => setSchema((current) => ({ ...current, fields: [...current.fields, blankField()] }))}><Plus size={14} />Add field</button>}
          </div></div>
          {!advanced ? <div className="schema-fields">{schema.fields.length ? schema.fields.map((field) => <FieldEditor key={field.field_id} field={field} editable={canManage && !activeTemplate?.is_approved}
            onChange={(updated) => setSchema((current) => ({ ...current, fields: replaceField(current.fields, field.field_id, updated) }))}
            onRemove={() => setSchema((current) => ({ ...current, fields: current.fields.filter((item) => item.field_id !== field.field_id) }))} depth={0} />)
            : <EmptyState title="No fields in this schema">Add a field, or use local interpretation to draft a schema from a guideline.</EmptyState>}</div>
            : <textarea className="schema-json-editor" spellCheck={false} value={advancedDraft} disabled={!canManage || !!activeTemplate?.is_approved}
              onChange={(event) => { setAdvancedDraft(event.target.value); try { const parsed = JSON.parse(event.target.value) as FieldSchema
                if (!parsed || parsed.schema_version !== 1 || !Array.isArray(parsed.fields) || !parsed.fields.every(isFieldShape)) throw new Error('A schema must contain valid version 1 field definitions.')
                setSchema(parsed); setAdvancedError('')
              } catch { setAdvancedError('JSON is incomplete or invalid; the last valid schema is still loaded.') } }} />}
          {validation && <p className="form-error-text">{validation}</p>}
          {advancedError && <p className="form-error-text" role="alert">{advancedError}</p>}
          {canManage && <div className="schema-footer"><span>Schema format 1 · JSON is validated by the backend on save and approval</span>
            {activeTemplate && !activeTemplate.is_approved ? <button className="button button-primary" disabled={approve.isPending || !!validation} onClick={() => {
              if (window.confirm('Approve this schema version for extraction?')) approve.mutate(activeTemplate.id)
            }}><Check size={15} />Approve schema</button> : activeTemplate?.is_approved ? <button className="button button-secondary" onClick={() => {
              setSelectedGuidelineId(activeTemplate.guideline_id ?? selectedGuidelineId); setActiveTemplateId(''); setInterpretation(false)
              notify('A new draft can now be created from this approved version.', 'info')
            }}><Plus size={15} />Create a revision draft</button> : <button className="button button-primary" disabled={createTemplate.isPending || !!validation || !!advancedError || !templateName.trim()} onClick={() => createTemplate.mutate()}>
              <Plus size={15} />{createTemplate.isPending ? 'Saving…' : 'Save unapproved template'}</button>}
          </div>}
          {!canManage && <p className="field-hint">Your project role is read-only for guideline and schema changes.</p>}
        </section>
      </div>
    </div>
  </>
}

function GuidelineVersion({ item, active, onSelect }: { item: Guideline; active: boolean; onSelect: () => void }) {
  return <button className={`guideline-version ${active ? 'guideline-version-active' : ''}`} onClick={onSelect}>
    <span className="version-icon"><FileText size={16} /></span><span><b>{item.title}</b><small>v{item.version} · {item.original_filename ?? 'Text guideline'}</small></span>
    <span className="version-current">{item.is_active ? 'Current' : ''}</span><ChevronRight size={15} /></button>
}

function FieldEditor({ field, editable, onChange, onRemove, depth }: { field: FieldDefinition; editable: boolean; onChange: (field: FieldDefinition) => void; onRemove: () => void; depth: number }) {
  const changeType = (data_type: FieldDefinition['data_type']) => {
    if (data_type === 'object') onChange({ ...field, data_type, fields: field.fields ?? [], items: null })
    else if (data_type === 'list') onChange({ ...field, data_type, fields: [], items: field.items ?? blankField('string', `item_${crypto.randomUUID().slice(0, 8)}`) })
    else onChange({ ...field, data_type, fields: [], items: null })
  }
  const childFields = field.data_type === 'list' ? field.items?.fields ?? [] : field.fields ?? []
  const setChildFields = (fields: FieldDefinition[]) => field.data_type === 'list' && field.items
    ? onChange({ ...field, items: { ...field.items, fields } }) : onChange({ ...field, fields })
  return <article className={`field-editor depth-${Math.min(depth, 4)}`}>
    <div className="field-editor-header"><span className="drag-grip" aria-hidden="true">⋮⋮</span><div className="field-editor-grid">
      <label className="field-label">Display label<input disabled={!editable} value={field.display_name} onChange={(event) => onChange({ ...field, display_name: event.target.value })} /></label>
      <label className="field-label">Stable field ID<input disabled={!editable} value={field.field_id} onChange={(event) => onChange({ ...field, field_id: event.target.value.replace(/[^a-zA-Z0-9_.-]/g, '_') })} /></label>
      <label className="field-label">Value type<select disabled={!editable} value={field.data_type} onChange={(event) => changeType(event.target.value as FieldDefinition['data_type'])}>
        {['string', 'integer', 'decimal', 'boolean', 'date', 'object', 'list'].map((type) => <option key={type}>{type}</option>)}</select></label>
      <label className="required-toggle"><input type="checkbox" disabled={!editable} checked={field.required} onChange={(event) => onChange({ ...field, required: event.target.checked })} />Required</label>
    </div>{editable && depth === 0 && <button className="remove-field" aria-label={`Remove ${field.display_name}`} onClick={onRemove}>Remove</button>}</div>
    <div className="field-constraints">
      <label className="field-label">Extraction guidance<input disabled={!editable} value={field.instructions ?? ''} onChange={(event) => onChange({ ...field, instructions: event.target.value })} placeholder="Optional field-specific instruction" /></label>
      {['string', 'date'].includes(field.data_type) && <label className="field-label">Labels or enum <input disabled={!editable} value={((field.constraints.labels ?? field.constraints.enum ?? []) as unknown[]).join(', ')} onChange={(event) => onChange({ ...field, constraints: { ...field.constraints, labels: event.target.value.split(',').map((item) => item.trim()).filter(Boolean) } })} placeholder="Comma-separated accepted labels" /></label>}
      {['integer', 'decimal'].includes(field.data_type) && <div className="constraint-bounds"><label className="field-label">Minimum<input type="number" disabled={!editable} value={field.constraints.minimum as number ?? ''} onChange={(event) => onChange({ ...field, constraints: { ...field.constraints, minimum: event.target.value ? Number(event.target.value) : undefined } })} /></label><label className="field-label">Maximum<input type="number" disabled={!editable} value={field.constraints.maximum as number ?? ''} onChange={(event) => onChange({ ...field, constraints: { ...field.constraints, maximum: event.target.value ? Number(event.target.value) : undefined } })} /></label></div>}
      {(field.data_type === 'date' || field.data_type === 'string') && <label className="missing-toggle"><input type="checkbox" disabled={!editable} checked={Boolean(field.constraints.allow_missing_approval)} onChange={(event) => onChange({ ...field, constraints: { ...field.constraints, allow_missing_approval: event.target.checked } })} />Permit reviewer-approved missing value</label>}
    </div>
    {field.data_type === 'object' && <NestedFields fields={childFields} editable={editable} depth={depth + 1} onChange={setChildFields} />}
    {field.data_type === 'list' && field.items && <div className="list-item-schema"><div className="nested-heading"><b>Repeated item schema</b><select disabled={!editable} aria-label="List item type" value={field.items.data_type === 'object' ? 'object' : 'string'} onChange={(event) => {
      const object = event.target.value === 'object'
      const item = field.items!
      onChange({ ...field, items: object ? { ...item, data_type: 'object', fields: item.fields?.length ? item.fields : [blankField()] } : { ...item, data_type: 'string', fields: [], items: null } })
    }}><option value="string">List of values</option><option value="object">List of records</option></select></div>
      {field.items.data_type === 'object' ? <NestedFields fields={childFields} editable={editable} depth={depth + 1} onChange={setChildFields} /> : <p className="field-hint">Each item is a {field.items.data_type} value.</p>}
    </div>}
  </article>
}

function NestedFields({ fields, editable, depth, onChange }: { fields: FieldDefinition[]; editable: boolean; depth: number; onChange: (fields: FieldDefinition[]) => void }) {
  return <div className="nested-fields">{fields.map((field) => <FieldEditor key={field.field_id} field={field} editable={editable} depth={depth}
    onChange={(updated) => onChange(fields.map((current) => current.field_id === field.field_id ? updated : current))}
    onRemove={() => onChange(fields.filter((item) => item.field_id !== field.field_id))} />)}
    {editable && <button className="add-nested-field" onClick={() => onChange([...fields, blankField()])}><Plus size={14} />Add {depth > 1 ? 'nested field' : 'field'}</button>}
    {fields.length === 0 && !editable && <span className="field-hint">No nested fields.</span>}
  </div>
}

function replaceField(fields: FieldDefinition[], id: string, updated: FieldDefinition): FieldDefinition[] {
  return fields.map((field) => {
    if (field.field_id === id) return updated
    return { ...field, fields: field.fields ? replaceField(field.fields, id, updated) : field.fields,
      items: field.items ? { ...field.items, fields: field.items.fields ? replaceField(field.items.fields, id, updated) : field.items.fields } : field.items }
  })
}

function schemaValidation(schema: FieldSchema): string | undefined {
  if (!schema || !Array.isArray(schema.fields) || schema.fields.length === 0) return 'Add at least one field before saving a template.'
  if (!schema.fields.every(isFieldShape)) return 'Every field needs an ID, display name, supported value type and valid child definitions.'
  const ids: string[] = []
  let problem: string | undefined
  const walk = (field: FieldDefinition) => {
    if (!/^[A-Za-z][A-Za-z0-9_.-]{0,99}$/.test(field.field_id)) problem ||= `Field ID “${field.field_id}” must begin with a letter and contain only letters, digits, dots, dashes or underscores.`
    ids.push(field.field_id)
    if (field.data_type === 'object' && !field.fields?.length) problem ||= `Object field “${field.display_name}” needs at least one child field.`
    if (field.data_type === 'list' && !field.items) problem ||= `List field “${field.display_name}” needs an item definition.`
    field.fields?.forEach(walk)
    if (field.items) walk(field.items)
  }
  schema.fields.forEach(walk)
  if (!problem && new Set(ids).size !== ids.length) problem = 'Field IDs must be unique across the schema.'
  return problem
}

function isFieldShape(value: unknown): value is FieldDefinition {
  if (!value || typeof value !== 'object') return false
  const field = value as Partial<FieldDefinition>
  const types = ['string', 'integer', 'decimal', 'boolean', 'date', 'object', 'list']
  return typeof field.field_id === 'string' && typeof field.display_name === 'string' && types.includes(field.data_type ?? '')
    && typeof field.required === 'boolean' && !!field.constraints && typeof field.constraints === 'object'
    && (field.fields === undefined || Array.isArray(field.fields) && field.fields.every(isFieldShape))
    && (field.items === undefined || field.items === null || isFieldShape(field.items))
}
