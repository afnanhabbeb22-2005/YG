# Export Center API

All routes require the existing authenticated session and CSRF header for mutations. Project access is checked against `export.create` or `export.read`; workbook uploads, export metadata, jobs and generated files are project scoped.

## Client workbook mapping

- `POST /api/projects/{project_id}/export-templates/upload` multipart `file`: retains a separate original `.xlsx` (20 MB maximum) and returns worksheet names. Macro-enabled workbooks are rejected.
- `GET /api/projects/{project_id}/export-templates`: lists project workbook templates and whether a mapping has been explicitly approved.
- `GET /api/export-templates/{template_id}/headers?worksheet=…&header_row=1&extraction_template_id=…`: previews selected headers and returns suggestions marked `suggestion_approved:false`. Suggestions compare normalized field names, descriptions and aliases and remain suggestions until reviewed.
- `PUT /api/export-templates/{template_id}/mapping`: stores a mapping only after the user confirms worksheet, header row, first data row, schema fields, destination columns, blank handling and optional worksheets. Required extraction fields must be mapped. The extraction schema type is authoritative.
- `GET /api/export-templates/{template_id}/original`: downloads the preserved uploaded source workbook.

The workbook is reopened for output as a separate file. The selected worksheet receives rows at the configured starting row; unrelated worksheets remain. Existing formulas are retained and are not evaluated by the server; mappings that would overwrite formula cells or merged-cell destinations are rejected. Only upload workbooks and formulas from trusted project users. Optional `Review issues`, `Evidence` and `Processing summary` sheets are opt-in and are never added to a client workbook by default.

## Export jobs

`POST /api/projects/{project_id}/exports` queues an asynchronous export. The request selects `mode` (`verified` or `draft`), an approved `extraction_template_id`, and optionally a client template, `document_id`, unique `record_ids`, `batch_id`, output filename, `sort_by`, ordered dynamic `columns`, blank-value policy, `allow_partial`, and extra worksheets. Omitting document and record filters selects project records for the approved extraction template.

Verified mode includes records only when `human_verified=true` and `review_status=approved`; unresolved rows are excluded and counted by status. At generation time the record version and template version must still equal the captured snapshot. Within a verified record, only approved/edited field values are written; allowed missing/illegible states remain blank or use explicitly selected markers. Draft mode includes unresolved records and never labels them verified.

Batch-scoped exports require a terminal batch and the batch's extraction template version. If any batch documents failed, were cancelled, or remain incomplete, the request returns HTTP 409 unless the user explicitly sets `allow_partial:true`; duplicate documents are counted separately. The export snapshot records included/excluded/failed/incomplete/duplicate document counts. A batch created with a client workbook uses its captured mapping, mapping hash, workbook file, extraction template version, and guideline ID/version even if project mappings are later revised. Legacy batches without a captured workbook mapping may select a current approved mapping.

- `GET /api/exports/{job_id}` returns persisted status, progress, counts, errors and download availability.
- `GET /api/projects/{project_id}/exports?page=1&page_size=25` returns protected project history.
- `POST /api/exports/{job_id}/retry` retries a failed job using the original record/version snapshot.
- `GET /api/exports/{job_id}/download` serves a completed workbook only to an authorized project user.

Export job records persist requester identity, mode, approved extraction-template version, client workbook/mapping, included/excluded counts, and each selected result ID/version/template version. Request and completion events are appended to the existing extraction audit log.

## Value and workbook safety

Schema fields determine output types. New dynamic workbooks also include stable `Record ID` and `Document ID` columns. Draft values use the stored raw prediction; verified values use the reviewed value. Numeric JSON values remain numeric (including negative values); numeric-looking strings remain text, preserving leading zeros. Dates and historical date strings are written as text rather than guessed or converted to Excel dates. Unicode and historical spellings are preserved. Missing and illegible fields remain blank unless status markers are selected. Draft review status, issues and evidence can be placed in separate opt-in sheets.

Strings are emitted as explicit XLSX string cells, so OCR/extracted strings beginning with `=`, `+`, `-` or `@` cannot become formulas. Uploaded workbooks are `.xlsx` only, at most 20 MB compressed / 150 MB expanded, at most 2,000 ZIP members, and no more than 2 million worksheet cells. Macros and embedded VBA are rejected. `openpyxl` preserves supported formulas, ordinary worksheet names, cell values, styles and unrelated sheets. Existing formulas in mapped destination cells are not overwritten; such mappings are rejected. Advanced Excel features (including macros, pivots, slicers, some drawings and unsupported extensions) are not guaranteed to survive a save. Test a copy for client templates that use such features.

Exports use the existing Redis-backed local worker and PostgreSQL job rows. A worker restart requeues running exports; the database queue is rescanned if Redis notification fails. Workbook rows are generated from paged record reads and a write-only sheet for new workbooks; no document images are loaded.
