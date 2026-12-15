import { afterEach, describe, expect, it, vi } from 'vitest'
import { api, definitionForLocator, setCsrfToken } from './api'
import type { FieldDefinition } from '../types/api'

afterEach(() => { vi.restoreAllMocks(); setCsrfToken('') })

describe('authenticated API client', () => {
  it('sends the cookie session and CSRF header for review changes', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(JSON.stringify({ result_id: 'r1', field_id: 'name', field: {}, review_status: 'in_review', version: 2 }), { status: 200, headers: { 'content-type': 'application/json' } }))
    setCsrfToken('csrf-test-token')
    await api.reviewField('r1', 'person[0].name', { action: 'approve', expected_version: 1 })
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toContain('/api/extraction-results/r1/fields/person%5B0%5D.name/review')
    expect((init?.headers as Headers).get('X-CSRF-Token')).toBe('csrf-test-token')
    expect(init?.credentials).toBe('include')
  })

  it('resolves dynamic definitions for repeated instance locators', () => {
    const child: FieldDefinition = { field_id: 'name', display_name: 'Person name', data_type: 'string', required: true, constraints: {} }
    const fields: FieldDefinition[] = [{ field_id: 'people', display_name: 'People', data_type: 'list', required: false,
      constraints: {}, fields: [], items: { field_id: 'person_item', display_name: 'Person', data_type: 'object', required: false,
        constraints: {}, fields: [child], items: null } }]
    expect(definitionForLocator(fields, 'people[3].name')).toBe(child)
    expect(definitionForLocator(fields, 'unknown[0].name')).toBeUndefined()
  })

  it('queues exports through the project API with cookie and CSRF protections', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(JSON.stringify({ job_id: 'job-1' }), { status: 202, headers: { 'content-type': 'application/json' } }))
    setCsrfToken('export-csrf')
    await api.createExport('project 1', { mode: 'verified', extraction_template_id: 'schema-1' })
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toContain('/api/projects/project%201/exports')
    expect((init?.headers as Headers).get('X-CSRF-Token')).toBe('export-csrf')
    expect(init?.credentials).toBe('include')
    expect(api.exportDownload('job/1')).toContain('/api/exports/job%2F1/download')
  })
})
