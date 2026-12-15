# Verified Project State

Audit date: 2026-12-14 (Asia/Calcutta)
Project: `D:\YG\YG1\historical-document-ai`

## Milestone 2B status

Runtime integration and end-to-end recognition have been exercised with existing local models, public benchmark material, PostgreSQL, Redis, FastAPI, and a Redis-backed worker. No client files were used or sent externally.

### Infrastructure and runtime

- Existing Compose services are running and healthy: PostgreSQL 16 and Redis 7.4. Existing named volumes `historical-document-ai_postgres_data` and `historical-document-ai_redis_data` were preserved.
- Backend `DATABASE_URL` and `REDIS_URL` point to localhost ports 5432 and 6379; both connectivity checks pass.
- Database is at Alembic head `c5a28d7416ef`. Recognition results and processing jobs have their expected foreign keys; the job idempotency index is unique.
- Paddle runs in `models/.venv-paddle/Scripts/python.exe`: PaddleOCR 3.2.0, PaddlePaddle 3.2.0. Both bundled PP-OCRv5 recognition and detection models were used.
- Kraken runs in WSL `Ubuntu-24.04` as `affu` using `/home/affu/historical-ai-envs/kraken/bin/python`: Kraken 6.0.3, Torch 2.7.1 CPU, Pillow 13.0.0. The existing McCATMuS model loaded and inferred successfully.
- Tesseract uses the bundled Windows executable and `models/tesseract_best`: Tesseract 5.5.3.20260724.

### Actual inference and API integration

| Test | Observed result |
|---|---|
| Paddle recognition-only, French `REF_001.png` | `PROVINCE`; model `latin_PP-OCRv5_mobile_rec`; score 0.9952 |
| Paddle recognition-only, Spanish `Moreno_026_1_001.png` | `Núm. 28`; model score 0.9902 |
| Paddle full-page detection/recognition on `FRA_002.png` | 34 detected regions, 32 with nonempty recognition output; this was a pipeline smoke test on a handwritten page, not an accuracy assessment |
| Kraken McCATMuS on `FRA_002.png` with saved automatic baseline segmentation | 38 lines; 1,819 output characters; average model confidence 0.9415; line baselines, polygons and scores were retained |
| FastAPI printed French test document | Uploaded public benchmark crop, rendered, preprocessed, queued, recognized by Paddle, and retrieved through the page-result API; `PROVINCE`, geometry `[1, 4, 81, 23]` |
| FastAPI Spanish empty-primary case | Plain-text Tesseract `spa` was empty; TSV alternative was retained separately; Paddle fallback selected and returned `De Sicilia\ncon poder`; result and both attempts persisted |
| Job idempotency and checkpoint recovery | Identical submission reused the job. Fault-injected failed/running states resumed from the existing page result without changing its result ID or text |
| Queued cancellation | A queued job was cancelled; a worker later consumed its stale Redis notification without processing it |

The Spanish route matches the inspected accelerated runner: plain-text Tesseract `spa` at PSM 7 first; Paddle only after empty/failed primary text; padded grayscale Tesseract PSM 7 then 13 only if Paddle also returns empty. TSV-derived text is stored as an alternate candidate and never controls this selection. Confidence values are model scores, not verified accuracy.

The integration project `Milestone 2B Public Benchmark Verification` contains three uploaded public benchmark images. Four recognition result rows and one cancelled job are present. One handwriting job initially failed because the test segmentation copy used the wrong path; the same job was resumed after placing the existing segmentation JSON under storage and then completed. No source dataset or benchmark result was edited.

### Background processing and resource controls

- `python -m app.worker --concurrency 4` runs a Redis-backed dispatcher without adding dependencies. PostgreSQL job rows are authoritative; Redis is the wake-up queue. A lease prevents multiple dispatchers, queued jobs are rescanned, and running jobs from a prior expired worker lease are requeued on worker startup.
- Processing jobs have deterministic idempotency keys, page checkpoints, progress, retry/resume, worker error reporting, and cancellation at page boundaries.
- Worker concurrency is configurable from 1 to 6 (default 4); recognition slots are capped at 4 by default. Tesseract uses one OpenMP thread, Paddle uses four CPU threads and batches text regions, and Kraken uses four CPU threads in its persistent WSL worker. Paddle and Kraken model processes are reused and closed on shutdown.
- Existing preprocessing outputs are reused. Completed page results are skipped on job retry.

## Verification commands and results

- `backend/.venv/Scripts/python.exe -m compileall -q app tests benchmark_recognition.py paddle_bridge.py kraken_bridge.py` — passed.
- `backend/.venv/Scripts/python.exe -m pytest -q tests/test_recognition.py tests/test_recognition_api.py` — **7 passed**. These are focused unit/API routing tests; the installed Starlette/httpx test client emits one deprecation warning.
- `backend/.venv/Scripts/python.exe -m alembic upgrade head` — applied `b7196d12c034` and `c5a28d7416ef`; PostgreSQL reports `c5a28d7416ef` current.
- Paddle and Kraken model inference commands were run with the dedicated existing environments; version and output details are listed above.
- FastAPI `TestClient` integration ran against live PostgreSQL, Redis, and a separate `app.worker` process for upload, rendering, preprocessing, recognition, result retrieval, fallback, idempotency, cancellation, and retry/recovery.
- `docker compose ps --all` — both services healthy. Backend PostgreSQL and Redis checks — both `True`.

## Changed application files

- OCR engines and bridge: `backend/app/services/ocr/{contract,model_router,recognition_service,tesseract_engine,paddle_engine,kraken_engine,job_service}.py`, `backend/paddle_bridge.py`, `backend/kraken_bridge.py`.
- Background worker: `backend/app/worker.py`.
- API/schema/persistence: `backend/app/api/recognition.py`, `backend/app/schemas/recognition.py`, `backend/app/main.py`, `backend/app/database/models.py`, migrations `b7196d12c034` and `c5a28d7416ef`.
- Benchmark runner/tests/docs: `backend/benchmark_recognition.py`, `backend/tests/test_recognition.py`, `backend/tests/test_recognition_api.py`, `docs/recognition-api.md`, `DEVELOPMENT_ROADMAP.md`, and this file.

## Remaining limitations and next milestone

- French, Spanish and Italian printed routes are configurable, but Italian recognition and Spanish/Italian handwriting have not been validated. The default McCATMuS route refuses non-French handwriting unless a model is explicitly selected.
- The full-page Paddle smoke used a handwritten French page; the printed French API test used an existing printed crop. Page-level layout/accuracy validation remains outstanding.
- Worker restart recovery was fault-injected after a saved page result and verified. Cancellation was exercised for queued work; cancellation during a multi-page active job and large-batch throughput have not been measured.
- No Celery dependency was installed; the smaller Redis list worker uses the existing Redis package and job table.
- The saved Spanish benchmark still has unverified language identity, training overlap, annotation alignment, and full-page validation. Its metrics are diagnostic and not production approval.

**M2B follow-on at that time:** multilingual representative validation and production hardening; extraction review follow-on is summarized in the Milestone 4 update below.

## Milestone 3 extraction update (2026-12-14)

Dynamic guideline-based extraction is implemented and locally exercised. Project guideline/template versions, nested/repeating typed schema contracts, local Ollama interpretation and extraction, explicit approval, persisted evidence-linked extraction records, and shared-worker job/API handling were added. PostgreSQL is at Alembic head `d27c6fa18a01`; prior recognition data was retained.

- Focused command: `backend/.venv/Scripts/python.exe -m pytest -q tests/test_extraction_service.py tests/test_recognition.py tests/test_recognition_api.py` — **13 passed**, one Starlette/httpx deprecation warning.
- Actual local inference: installed `qwen3-vl:2b-instruct` extracted `PROVINCE` from the public French reference text with a matching exact quote; reference ground truth is `PROVINCE`.
- Actual API/DB/shared-worker smoke: guideline and template creation/approval, extraction job queue and execution, status and result retrieval succeeded against the existing public recognition document. Stored evidence linked the recognition result and page and preserved geometry `[1,4,81,23]`. The record remained unverified.
- Added focused test coverage for recursive dynamic schema validation, deterministic labeled values, missing values, invalid evidence, malformed response shape, ambiguous historical date and missing nested required values.
- Detailed file list, API contract, outcomes and limitations: [MILESTONE_3_REPORT.md](MILESTONE_3_REPORT.md), [extraction-api.md](docs/extraction-api.md).

Remaining extraction work: reviewer edits and audit history, line-level coordinate association, duplicate/conflicting candidate handling, deeper multilingual and repeated-record validation, and guideline PDF/DOCX ingestion. No model was downloaded and no external service was used.

**M3 follow-on at that time:** extraction review/audit and multilingual guideline validation; implementation progress and open items are recorded in the Milestone 4 update below.

## Milestone 4 update (2026-12-14)

Evidence validation, guideline file ingestion and the core review/audit/workspace API are implemented. PostgreSQL is at Alembic head `4cb58f2f0ab1`; migrations were additive.

- Guideline PDF/DOCX/TXT/JSON ingestion now preserves generated-path originals, checksums, source metadata and warnings. DOCX tables are retained; scanned-PDF OCR uses existing local OCR, limited to 20 pages (implemented, not yet runtime-smoke-tested).
- Extraction evidence now includes source result, page, line/region pointer when geometry exists, OCR provenance, available coordinates/dimensions, and exact/normalized/ambiguous/unsupported validation. Same-region OCR disagreement is surfaced as a conflict.
- Field/record review transitions, validated evidence edits, explicit missing-value exceptions, optimistic version checks, audit events, project-filtered record/document lists, search, pagination and workflow summaries are available.
- Verification: compileall passed; **21 focused tests passed**, one Starlette/httpx deprecation warning. Actual TXT guideline API upload returned 201 with checksum. The DB-backed review integration test verifies field correction, submission, approval, audit and stale update handling in a rolled-back test transaction.
- Actual inference screening: Spanish public transcript fields exact 3/3 with exact evidence 3/3 on Qwen3-VL 2B (23.52 s). French handwriting contextual extraction remained unresolved: Qwen3-VL 2B selected the wrong repeated name and it was marked ambiguous (6.78 s); Qwen3-VL 4B returned 3/3 missing (66.05 s). Full results and dataset provenance are in [MILESTONE_4_REPORT.md](MILESTONE_4_REPORT.md).

**Production blockers:** there is no authentication/authorization, reviewer identity is null, and audit immutability is enforced by API convention only. Nested/repeated item review addressing and scanned-PDF OCR require more validation. Do not treat the current review approval flag as authenticated production verification.

**Next milestone:** implement authenticated project membership/reviewer roles, then finish indexed nested/repeated-field review and test scan-OCR, persistence across service restarts and representative multilingual extraction.

## Milestone 5A update (2026-12-14)

Authentication and backend security work is implemented. PostgreSQL is at Alembic head `6a0f74c2bd31`; migration added user/session/membership tables, nullable processing requester and audit reviewer identities, and a PostgreSQL trigger rejecting audit-event updates/deletes. The migration was applied without resetting or deleting existing records.

- Passwords use `hashlib.scrypt`; sessions use opaque random cookies with only token hashes in PostgreSQL, 12-hour configurable expiry, logout revocation, account deactivation revocation, CSRF validation and Redis login throttling. No default account exists; `python -m app.bootstrap_admin EMAIL` prompts for the first administrator and refuses to run after any user exists.
- Project roles are administrator, project manager, reviewer and viewer, with explicit permissions for project/document/guideline/recognition/extraction/review/approval/audit and reserved export. Every project, document, image, recognition, extraction, evidence, review, processing job and audit route is protected. Project and document list endpoints are filtered to explicit memberships. Legacy projects remain unassigned to non-admins until an administrator explicitly adds membership.
- Review audit events now include the authenticated reviewer ID and email. Corrections move submitted/approved/rejected records back to `in_review`; stale writes fail. Repeated object fields can be reviewed by result-local stable locators such as `people[0].name`. Original extracted values and evidence remain intact in the record/audit history.
- Processing jobs record the requesting user where queued from the API. Background workers continue to load project/document provenance from the persisted job and do not trust client-provided ownership.
- Added [security/frontend API contract](docs/security-and-frontend-api.md); updated [extraction API documentation](docs/extraction-api.md) and [Milestone 5A report](MILESTONE_5A_REPORT.md).
- Verification: additive Alembic migration applied; compileall passed; **27 focused tests passed** (one Starlette/httpx deprecation warning). Tests cover login success/failure, expiry/logout/deactivation, CSRF, project isolation, role denials, user assignment, authenticated reviewer audit attribution, repeated-item review, stale changes, DB trigger rejection, extraction/recognition regressions, upload limits and malformed files. Actual synthetic guideline ingestion passed for digital PDF, DOCX paragraph/table, and JSON. A generated scanned PDF was processed by the installed local OCR model and returned text in about 27 seconds. No model/dependency was downloaded or installed.

### Security limitations and next steps

- The app database credential owns the schema; a privileged database owner/superuser can remove or bypass the append-only trigger and alter rows. Production should separate schema migration ownership from a restricted runtime role before asserting resistance to compromised DB credentials. User deletion is not exposed by the API.
- `AUTH_COOKIE_SECURE` defaults to false for local HTTP development; set it true behind HTTPS. Restrict production CORS origins and trusted proxies to the deployed frontend/gateway.
- Repeated-item review uses stable locators relative to one immutable extraction result. Deeply nested repeated descendants and list reordering across re-extractions need more representative validation.
- The frontend was added in Milestone 5B below. Excel export remains a later milestone.

## Milestone 5B update (2026-12-14)

The API-connected React application is implemented. The frontend uses React 19, TypeScript, Vite, React Router, TanStack Query and Lucide with a same-origin `/api` proxy; no remote fonts, analytics, AI or document services are used.

- Screens include login, dashboard, projects and project membership management, document library/upload, document inspection, guideline/schema studio, processing center, record explorer, split evidence verification/audit, and administrator account management.
- The centralized API client sends cookies and CSRF tokens, supports real upload progress, and maps current backend response contracts. The UI scopes actions to backend permissions. Recognition confidence is clearly labeled as a model score. Original page geometry is displayed only when present; unsupported handwriting segmentation is explained and disabled.
- Evidence viewer supports source/processed page variants, thumbnails, image-size-based SVG coordinate overlays, selected evidence, zoom, fit, pan, fullscreen and keyboard page/zoom shortcuts. Verification supports dynamic fields, repeated-item locators, evidence references, candidate predictions, optimistic version conflicts, field/record review and audit history.
- Added protected API access to project membership listings and original guideline downloads for features already supported by existing storage/authorization. Updated [security/frontend API contract](docs/security-and-frontend-api.md).
- Verification: `frontend/npm run build` passed; `frontend/npm test` passed (**5 tests**); backend `python -m compileall -q app` passed and `python -m pytest -q tests` passed (**27 tests**, one upstream Starlette/httpx deprecation warning). Local Vite served the application with HTTP 200; through its proxy FastAPI `/health` returned healthy with PostgreSQL and Redis connected, and `/api/auth/me` correctly returned 401 without a session.
- Existing local model-backed document recognition/extraction smoke tests remain those recorded in Milestones 2B–4. This turn did not create credentials or repeat those experiments. Browser-driven authenticated upload-to-review, screenshot review and viewports were not run because no administrator account is provisioned and no browser automation runtime is available in the workspace.

Limitations: baseline-segmentation upload/selection is not present in the secured backend, so handwriting recognition is disabled in the UI; OCR transcription editing is not exposed by the backend API; processing history is currently kept as recent job IDs in that browser; export remains unimplemented. There is no default account. Initialize the first administrator with `cd backend; .venv\Scripts\python.exe -m app.bootstrap_admin ADMIN_EMAIL`, then explicitly activate accounts and assign project memberships through the admin interface.

**Next planned work at the time:** representative OCR validation and deployment hardening. The Milestone 6 export implementation and current next milestone are recorded below.

## Milestone 6 update (2026-12-14; verified 2026-12-15)

Dynamic XLSX generation, client workbook mapping and the Export Center are implemented. PostgreSQL migration `8b73c91ad440` adds project-scoped client workbook templates and persistent export jobs; it was applied additively.

- Project managers and administrators can upload `.xlsx` client workbooks, select worksheets/header/data rows, inspect unapproved field-match suggestions, explicitly approve reusable mappings, and preserve original files separately from outputs.
- Export jobs support project/document/selected-record scope, approved extraction schema columns, custom output labels/order, source record/document IDs, verified and draft modes, missing/illegible handling, deterministic sorting, and opt-in evidence/issues/summary sheets. Verified mode excludes unresolved records and only writes field values with a human-approved disposition. Draft mode retains raw stored predictions and unverified state.
- Jobs persist requester, record versions, extraction template version, client mapping and status. The existing worker generates exports asynchronously, reads rows in batches, retries failures, and recovers exports left running at restart. Downloads resolve through project authorization.
- At Milestone 6 formula cells were rejected; Milestone 8A now preserves trusted workbook formulas except where a mapped output would overwrite them. Formula-looking extracted data is always written as XLSX string cells. Leading-zero identifiers, Unicode, raw historical spellings and date strings are preserved. Existing workbook sheets and ordinary cell formatting are retained where supported.
- Verification: 2026-12-15 infrastructure is healthy for PostgreSQL/Redis; Alembic current and head is `8b73c91ad440`. Full backend suite **33 passed** with one Starlette/httpx deprecation warning; export suite **6 passed**; compileall passed. Frontend Vitest **6 passed**, TypeScript check passed, and production build passed. Authenticated API/worker tests covered verified exclusions, draft inclusion, mapping approval, protected downloads, reviewer denial, Unicode, formula text, nested/repeated values, leading zeros, worksheet preservation and workbook cell values.
- Public-data integration uses the already-persisted recognition/extraction chain for `FRA_VAL_001_REF_001.png`, including stored evidence `PROVINCE`; a retained test created a temporary manager, queued a draft export, executed the existing worker handler, downloaded the workbook and inspected `Records`, `Evidence` and `Processing summary`. Test credentials, database rows and files were rolled back. No OCR/LLM inference was repeated.
- Synthetic write-only generation measured: 100 records **0.059 s / 10,065 bytes**; 1,000 records **0.355 s / 53,494 bytes**; 10,000 records **3.412 s / 485,360 bytes**. Each output was reopened and row-count checked; timings exclude database query and HTTP transfer.
- Current ingestion limits and 1,000-file support assessment are in [bulk-upload-capacity.md](docs/bulk-upload-capacity.md). API request details and workbook safety rules are in [exports-api.md](docs/exports-api.md). Full report: [MILESTONE_6_REPORT.md](MILESTONE_6_REPORT.md).

Limitations: client `.xlsx` workbooks are capped at 20 MB compressed / 150 MB expanded, 2,000 ZIP entries and 2 million cells; advanced workbook features may not survive openpyxl. Generated export storage has no retention policy or disk quota. There is no export cancellation route, and 1,000-file upload remains sequential and unverified with no aggregate size/disk check or server-side batch manifest. See the report for remaining details.

> **Milestone 8A update:** the later unified Client workflow now uses the persistent batch manifest, aggregate/disk checks, and three concurrent streamed uploads described in [bulk-upload-capacity.md](docs/bulk-upload-capacity.md); the Milestone 6 upload limitations above describe that milestone's state and are superseded for the current application. See [MILESTONE_8A_REPORT.md](MILESTONE_8A_REPORT.md) for current behavior and validation boundaries.

## Milestone 7A update (2026-12-15)

Large-scale document ingestion implementation is complete and migration `7a1b2c3d4e5f` is applied. The system now has persistent project batch and file-item rows, streamed resumable individual uploads, SHA-256 duplicate detection, configurable file/count/aggregate/disk limits, Redis upload-slot protection, batch start/resume/cancel/retry APIs and server batch history. The worker can coordinate existing rendering, preprocessing, recognition and extraction services for an uploaded batch. Batch records can be scoped through the existing Excel export API.

Verification: full backend suite **35 passed**; focused bulk/export suite **8 passed**; frontend **6 Vitest tests passed**, TypeScript passed and the production build passed. Synthetic staged uploads measured 10 files in 1.060 s, 100 files in 7.851 s, 500 in 38.819 s and 1,000 in 79.296 s, with zero HTTP upload failures and database/storage changes rolled back.

Limits are not hardware guarantees: 100 MB per file, 2,000 files per batch, 20 GB aggregate, 3 simultaneous uploads and a 10 GB free-disk reserve are configurable defaults. Full 1,000-image OCR/LLM throughput remains unverified and is not claimed.

Changed implementation areas include [backend/app/api/bulk.py](backend/app/api/bulk.py), [backend/app/services/bulk_processor.py](backend/app/services/bulk_processor.py), [backend/app/worker.py](backend/app/worker.py), [frontend/src/pages/DocumentsPage.tsx](frontend/src/pages/DocumentsPage.tsx), and [MILESTONE_7A_REPORT.md](MILESTONE_7A_REPORT.md).

## Milestone 7B update (2026-12-15)

Milestone 7B implementation adds stage checkpoints, durable claims, retry metadata, bounded document concurrency and measured resource telemetry. Migration `6f4a7b8c9d0e` is applied. Batch monitoring reports measured CPU, RAM, process RSS, disk, optional GPU/VRAM, queue depth and worker availability. Individual item cancellation/retry and batch restart recovery are implemented. Verification: 36 backend tests and 6 frontend tests passed, TypeScript and production build passed.

Real inference throughput remains unverified. A synthetic `benchmark_bulk_parallel.py` runner compares sequential and three-concurrency HTTP/DB ingestion without OCR or extraction claims.

**Next milestone:** Milestone 7 representative OCR validation and production hardening, with authenticated browser workflow checks, runtime database role separation, validated Italian/handwriting routes, and secure baseline-segmentation support.

## Milestone 7C update (2026-12-15)

Historical page-quality assessment, adaptive preprocessing profiles, profile-aware recognition routing, persisted recognition comparison and extraction validation summaries are implemented. Migration head is `2b3c4d5e6f7a`. Hardware verified: Xeon E5-2678 v3, 12 cores/24 threads, approximately 16 GB RAM and Quadro P400 2 GB VRAM.

Verification: 41 backend tests, 6 frontend tests, TypeScript and production build passed. A real 9-document existing-document benchmark completed with quality 392.539 s, recognition 63.281 s, extraction 171.442 s and 0 failures. Accuracy was not claimed because verified document-level ground truth was unavailable. See [MILESTONE_7C_REPORT.md](MILESTONE_7C_REPORT.md).

## Milestone 8A update — unified client workflow

The project-scoped Client workflow connects document/folder uploads, guideline interpretation, dynamic extraction schema approval, workbook upload/mapping approval, persistent batch processing, review links, and batch-scoped draft/verified Excel downloads. It reuses existing services and stores the approved extraction/guideline versions plus workbook/mapping snapshot in the batch's existing JSONB summary; no migration was needed.

Verification: **43 backend tests passed**, **7 frontend tests passed**, TypeScript check, production build, backend compile, PostgreSQL/Redis connectivity and `git diff --check` passed. Alembic current/head is `2b3c4d5e6f7a`. A public persisted `PROVINCE` extraction was exported through the existing worker into an uploaded client workbook and downloaded through the protected route; workbook cells, worksheet retention, number format and unchanged original were checked. No new OCR/LLM run or browser upload was performed. The 1,000-file selection is accepted within configured limits, but 1,000-file processing performance remains unverified.

Current bulk limits are 100 MB/file, 2,000 files/batch, 20,000 MB aggregate, three uploads concurrently, 500 PDF pages/TIFF frames, 50 MP/image/page/frame, and a 10 GB free-disk reserve. Duplicates are project-scoped SHA-256 matches and are skipped/recorded by default. See [MILESTONE_8A_REPORT.md](MILESTONE_8A_REPORT.md) for the complete changed-file list and distinctions between implemented, tested and unverified behavior.

**Recommended priorities before further milestone work:** complete an authenticated fresh 3–5-document upload-to-download browser run; close Milestone 7 DB-credential separation and authenticated review-flow gaps; validate Italian/handwriting and secure baseline segmentation; then measure staged inference capacity separately from ingestion.
