# Extraction and human review API

All routes are local FastAPI endpoints under `/api`. OCR/LLM processing uses existing local components; Ollama defaults to `http://127.0.0.1:11434` and `qwen3-vl:2b-instruct`. No cloud inference or model download is used. All project/document/result routes require an authenticated session and explicit project membership; see [security and frontend API contract](security-and-frontend-api.md).

## Guideline and template workflow

| Method and path | Purpose |
|---|---|
| `POST /projects/{project_id}/guidelines` | Create plain-text or structured-JSON guideline version (`title`, `guideline_text` or `structured_rules`). |
| `POST /projects/{project_id}/guidelines/upload` | Multipart `title` and `file`: PDF, DOCX, TXT, JSON. Original is stored with SHA-256, source locations and warnings. |
| `GET /projects/{project_id}/guidelines`, `GET /guidelines/{guideline_id}` | List versions or retrieve one guideline. |
| `POST /guidelines/interpret` | JSON `{guideline_id, template_name}`; returns a schema proposal, never approves it. |
| `POST /projects/{project_id}/templates` | Create an unapproved template with `name`, optional `guideline_id`, and `field_schema`. |
| `GET /projects/{project_id}/templates` | List template versions. |
| `POST /templates/{template_id}/approve` | Validate and explicitly approve a schema. |

`field_schema` has `schema_version`, `instructions`, and dynamic `fields`. Field definitions support `field_id`, display name, description, type (`string`, `integer`, `decimal`, `boolean`, `date`, `list`, `object`), required state, instructions, constraints, cardinality, output format, nested fields and list item definitions. Nesting is limited to 8; a schema may contain up to 500 fields. JSON guideline files must contain a valid schema. DOCX paragraphs and tables are retained as text with paragraph/table-row references. PDF digital text is extracted by page; scanned empty pages use local OCR when project language is French, Spanish or Italian, limited to 20 pages. Upload limit is 30 MB.

## Processing and evidence

| Method and path | Purpose |
|---|---|
| `POST /documents/{document_id}/templates/{template_id}/extract` | Queue extraction; JSON body may specify `template_version`. Document and template must share a project. Template must be approved. |
| `GET /jobs/{job_id}` | Shared processing status and result count. |
| `POST /jobs/{job_id}/resume`, `DELETE /jobs/{job_id}` | Resume or cancel through existing job controls. |
| `GET /extraction-jobs/{job_id}/results`, `GET /extraction-results/{result_id}` | Retrieve result records and their fields/evidence. |

Field results retain machine `raw_value`, `normalized_value`, status, issues, candidates, model/extraction provenance and a separate `review` object. Evidence contains source recognition-result ID, page ID, source region/line ID when available, exact quote, geometry/polygon where stored, coordinate-space label, original page dimensions when readable, engine and model. Granularity is explicitly `page`, `region`, or `line`; absent coordinates/dimensions are `null`, never synthesized. Validation status distinguishes exact, normalized, ambiguous and unsupported matches. Evidence may refer to several spans/pages.

Milestone 7C persists a machine-readable `validation_results` summary on every extraction record. It reports field count, missing/unsupported/ambiguous counts and per-field status, issues, evidence count and human-verification state. Validation is evidence-preserving and does not infer unsupported document values.

## Review contract

`POST /extraction-results/{result_id}/fields/{field_id}/review` accepts `{action, expected_version, value?, candidate_index?, evidence?, notes?}`. Actions: `approve`, `edit`, `reject`, `missing`, `illegible`, `ambiguous`, `select_candidate`, `reopen`. Corrected values must pass template type/constraints and cite valid source quotes belonging to that document. Stale `expected_version` returns HTTP 409; invalid evidence/values return 422. Model values remain unchanged; reviewer decisions are stored separately.

`POST /extraction-results/{result_id}/review` accepts `{action, expected_version, acknowledge_missing?, notes?}`. Actions: `submit`, `approve`, `reject`, `reopen`. Approval requires all fields to have reviewer dispositions. A missing-value exception is allowed only when the relevant template field has `constraints.allow_missing_approval: true` and the request sets `acknowledge_missing: true`. Conflicting/ambiguous fields must be resolved first. Approved output is never created by extraction itself.

Audit history is append-only at the API and database-trigger layers. `GET /projects/{project_id}/audit-events` supports `result_id`, `page`, and `page_size` filters. Events store the authenticated reviewer user ID and email, previous/new values and statuses, notes, evidence, job, guideline/template version and timestamp. Privileged database owners can remove or bypass the trigger; see the [security contract](security-and-frontend-api.md).

## Project workspace

- `GET /projects/{project_id}/workspace/documents?page=1&page_size=25`
- `GET /projects/{project_id}/records?document_id=&template_id=&review_status=&field_status=&language=&q=&page=1&page_size=25`
- `GET /projects/{project_id}/workflow-summary`
- `GET /projects/{project_id}/audit-events?result_id=&page=1&page_size=50`

List responses contain `items`, `page`, `page_size`, and `total`; page size is limited to 100. `field_status=conflicting` surfaces unresolved conflicts; other accepted values are `supported`, `missing`, `ambiguous`, and `unsupported`. Search covers JSON field values. The summary reports document count, jobs by type/status, record counts by review status and failed jobs. Re-extraction is versioned by template; an existing result is not overwritten, so previous approved results remain available.

## Frontend flow and limitations

Use **Client workflow** at `/projects/{project_id}/process` to select/upload source documents, upload or select a guideline and XLSX workbook, interpret and review the dynamic proposal, explicitly approve the extraction template, and inspect and approve the workbook mapping in one project screen. Starting the batch uses the existing persistent bulk worker and captures template/guideline/mapping versions. Monitor, retry or cancel items there, then create a draft or verified batch-scoped workbook after the batch is terminal. Draft exports are explicitly unverified; partial batches require confirmation.

The advanced pages remain available: Guideline Studio can revise schemas, Documents provides document-level operations, Records provides search, and Export Center supports other project/document/record scopes. Review APIs remain the authority for human dispositions and audit history. Image endpoints require the same project membership as the source page. DOCX tables are returned as table-row text rather than a pagination model. Coordinate mapping uses the recognition output's stored page frame; unusual external crop transforms require additional validation before viewer deployment.
