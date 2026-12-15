# Milestone 8A — Unified client processing workflow

## Outcome

The application now has a project-scoped **Client workflow** that brings bulk documents, extraction guidelines, an Excel template, batch monitoring, review links, and client-format exports together. It reuses existing APIs and worker services; advanced Documents, Guideline Studio, Records, and Export Center pages remain available.

The workflow is implemented and focused regression tests pass. A fresh multi-document OCR/HTR-to-extraction run was not performed, so the complete user journey through new inference is not claimed as end-to-end verified.

## Delivered

- Unified React screen for selecting multiple files/folders, uploading historical documents, selecting/uploading guidelines and `.xlsx` templates, and displaying upload, interpretation, schema, and workbook structure.
- Dynamic schema-to-column suggestions use field names, descriptions, and aliases. Ambiguous/unmatched fields remain for explicit user resolution; schema and mapping approvals remain explicit.
- Batch creation captures approved extraction-template and guideline IDs/versions and the client workbook, its mapping, and a canonical mapping hash in the existing batch `summary` JSONB. Export jobs use this frozen workbook configuration rather than silently accepting a later mapping edit.
- The existing persistent batch worker remains responsible for document processing. Monitoring includes upload/processing counts, current stages, retries, duplicates, extracted records, review-needed records, and links to verification. Existing retry/cancel controls are reused.
- The existing batch-scoped export worker supports draft and verified modes, protected downloads, deterministic record ordering, and explicit confirmation for incomplete partial batches. Duplicate counts are reported separately.
- Client workbook output is made from the preserved original file. Existing formulas, non-target sheets, mapped worksheet headers and supported formatting remain; formulas and merged-cell destinations cannot be overwritten by a mapping. Formula-like extracted strings are written as text. No default evidence/issues/summary sheets are added to client workbooks.
- Updated README, API/capacity documentation, Milestone 6 formula support note, project state, and roadmap.

## Existing services reused

- Project membership/authentication, guideline upload and interpretation, approved extraction templates, extraction/evidence persistence, bulk manifests and resumable uploads, stage-based batch worker, resource monitoring, review/approval, client workbook upload/mapping, asynchronous export jobs, and authorized downloads.
- No new infrastructure, model, mandatory dependency, or database table was introduced.

## Database and migration

- No migration was needed. Batch configuration is stored in the existing `BulkUploadBatch.summary` JSONB field.
- PostgreSQL connectivity and Redis `PING` succeeded.
- Alembic current and head both report `2b3c4d5e6f7a`.

## Verification

- Backend: `python -m pytest -q tests` — **43 passed**, with one existing Starlette/httpx `TestClient` deprecation warning. `python -m compileall -q app` passed.
- Frontend: `npm test` — **7 tests passed**; `npx tsc -b --pretty false` passed; `npm run build` passed.
- `git diff --check` passed.
- The public-document integration test uses the already persisted extraction for `FRA_VAL_001_REF_001.png` (`PROVINCE`). It uploads a temporary client workbook, approves a dynamic mapping, creates a batch configuration, runs the existing export worker, downloads the protected workbook, and inspects the target worksheet/value, text number format, retained non-target worksheet, and byte-identical original template. Database changes are rolled back. This test does **not** upload/process a new image or rerun OCR/LLM.
- Focused export tests also cover Unicode, leading-zero identifiers, nested/repeated schema paths, formula-safe text, retained formulas/styles/column widths/merged cells, partial-export gating, mapping snapshots, and project permissions.
- The application route was loaded in the local browser, but no real documents, guideline, or workbook were uploaded through the browser during this verification.
- No new workbook performance benchmark was run. Existing Milestone 6 synthetic generation measurements remain the reference: 100 records **0.059 s**, 1,000 **0.355 s**, and 10,000 **3.412 s**. Those timings are for dynamic workbook generation and are not measurements of this workflow's client-template processing or full database/HTTP latency.

## Confirmed bulk upload capacity

Source defaults and checks are documented in [bulk-upload-capacity.md](docs/bulk-upload-capacity.md):

- 100 MB maximum per file, including images and PDFs.
- 2,000 files per logical batch; one streamed file per request.
- 20,000 MB maximum aggregate batch size.
- Three concurrent uploads by default.
- PDF limit: 500 pages. TIFF limit: 500 frames.
- 50 megapixels per image/page/frame.
- Upload is rejected below the configured 10 GB free-disk reserve; this check does not reserve the estimated batch size.
- SHA-256 project-scoped duplicate detection; duplicates are recorded/skipped by default and can be explicitly allowed.

The unified UI accepts a 1,000-file selection within those configured count/size limits. A 1,000-file unified upload or inference run was not performed. The Start Processing action can queue the whole batch through the existing worker without individually starting each document, but sustained bulk OCR/HTR/extraction capacity is unverified.

## Changed files

- Backend: `backend/app/api/bulk.py`, `backend/app/api/exports.py`, `backend/app/schemas/exports.py`, `backend/app/services/exports/engine.py`.
- Backend tests: `backend/tests/test_bulk_ingestion.py`, `backend/tests/test_exports.py`.
- Frontend: `frontend/src/app/App.tsx`, `frontend/src/layouts/AppLayout.tsx`, `frontend/src/pages/ExportCenterPage.tsx`, `frontend/src/pages/ProjectProcessingPage.tsx`, `frontend/src/pages/ProjectProcessingPage.test.ts`, `frontend/src/services/api.ts`, `frontend/src/styles.css`, `frontend/src/types/api.ts`.
- Documentation: `README.md`, `docs/bulk-upload-capacity.md`, `docs/exports-api.md`, `docs/extraction-api.md`, `MILESTONE_6_REPORT.md`, `PROJECT_STATE.md`, `DEVELOPMENT_ROADMAP.md`, and this report.

## Remaining limitations and recommended priorities

1. Run a fresh authenticated 3–5-document browser workflow with representative guidelines and a client workbook, and verify newly persisted OCR/HTR, extraction, review flags, and downloaded values. This was not completed here; no accuracy claim is made.
2. Before promising 1,000-file processing, run staged upload and real inference capacity/recovery checks on representative French, Spanish, Italian, and handwriting materials, without confusing ingestion throughput with inference throughput.
3. Continue the outstanding Milestone 7 hardening: authenticated browser upload-to-review verification, least-privilege separation of runtime DB credentials from migration ownership, and validated Italian/handwriting routes and secure baseline-segmentation support.
4. Unsupported advanced Excel extensions/features (including macros, pivots, slicers, and some drawings) are not guaranteed to survive `openpyxl`; test copies of client workbooks that use them.

## Using the workflow

1. Sign in and select/create a project, then open **Client workflow**.
2. Choose a folder or multiple supported files and supply the project's guideline and `.xlsx` output template.
3. Interpret the guideline, review/approve its dynamic schema, then inspect and approve the proposed workbook mapping.
4. Start processing and monitor the persisted batch. Open review links for records requiring attention.
5. After the batch is terminal, choose draft or verified export. Draft data is unverified; incomplete batches require explicit partial-export confirmation. Download through the protected workbook action.
