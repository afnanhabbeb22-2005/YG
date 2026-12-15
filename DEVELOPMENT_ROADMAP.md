# Development Roadmap

This roadmap starts from the verified state in [PROJECT_STATE.md](PROJECT_STATE.md). Keep the current FastAPI, SQLAlchemy, PostgreSQL, Redis, local model assets, storage, rendering, preprocessing, and OCR adapters. Extend the existing application in milestones; do not replace completed modules.

## Milestone 3: Dynamic guideline extraction and shared job integration

**Status (2026-12-14): core implementation complete and exercised locally.** See [MILESTONE_3_REPORT.md](MILESTONE_3_REPORT.md).

- Added versioned project guidelines/templates, recursive field schemas, local Ollama interpretation, and explicit template approval.
- Added evidence-grounded hybrid extraction, raw/normalized separation, required/type/date checks, unsupported/missing states, and never-verified results.
- Added extraction persistence/migration and integrated job queueing, status, resume and worker recovery with existing `ProcessingJob` and Redis architecture.
- Focused service tests: 6 extraction tests plus 7 existing recognition tests passed; one Qwen3-VL 2B smoke and one FastAPI/PostgreSQL/shared-worker/results API flow returned the public reference value `PROVINCE` with matching evidence.
- Milestone 4 added the review/audit APIs and line/region references. Remaining work is indexed repeated-item review and broader multilingual validation.

## Milestone 4: Evidence validation, guideline ingestion and human review backend

**Status (2026-12-14): core backend implemented; production blocked on authentication/authorization and validation gaps.** See [MILESTONE_4_REPORT.md](MILESTONE_4_REPORT.md).

- Added bounded PDF/DOCX/TXT/JSON guideline ingestion, checksums, source references, DOCX table retention and local scanned-PDF OCR fallback.
- Added line/region/page evidence references and quote validation, conflict candidates, explicit review transitions, audit events, concurrency versioning, project record/document search and workflow summaries.
- Added migrations through `4cb58f2f0ab1`; **21 focused extraction/evidence/review/ingestion/recognition tests passed**.
- Small local extraction checks: Spanish public reference transcript 3/3 fields exact with exact evidence; French handwritten contextual extraction remains weak for both installed Qwen sizes. See report for inference runtimes and caveats.
- Authentication, authenticated reviewer identity, DB-enforced audit immutability, indexed repeated-item review, and scanned-PDF OCR runtime validation remain open. Review approvals are not production-authenticated.

## Milestone 2B: Runtime integration and end-to-end recognition

**Status (2026-12-14): implemented and exercised locally.** Existing Docker services were started with volumes preserved; PostgreSQL migrations `b7196d12c034` and `c5a28d7416ef` were applied. The isolated PaddleOCR 3.2.0 environment and Kraken 6.0.3 WSL environment were connected without installations/downloads. Printed French, Spanish recognition-only, full-page Paddle detection, McCATMuS handwriting, empty-primary Spanish fallback, FastAPI persistence, job idempotency, queued cancellation, and checkpoint recovery were exercised using public benchmark data. See [MILESTONE_2B_REPORT.md](MILESTONE_2B_REPORT.md) for commands and results.

- Added a persistent JSON-file IPC Paddle worker to isolate runtime output and cache local models.
- Corrected WSL routing to `Ubuntu-24.04`, user `affu`, and the existing Kraken virtualenv Python.
- Added PostgreSQL idempotency and a Redis-backed worker with bounded concurrency, page checkpoints, retry/resume, cancellation, worker lease/recovery, and no new package dependency.
- Italian quality, active multi-page cancellation, and large-batch throughput remain unverified.

## Milestone 1: Audit baseline and record state

- Record verified modules, partial features, benchmark provenance, limitations, and remaining work.
- Confirm active benchmark completion and reuse saved results rather than repeat expensive runs.
- Keep diagnostic accuracy separate from production claims.

**Exit criteria:** project state and roadmap are committed as documents; no claims exceed inspected evidence.

## Milestone 2: Recognition contract and unified OCR/HTR service

**Implementation status:** unified service, adapters, routes, persistence, fallback policy, benchmark runner and documentation are implemented. Runtime operation is covered by Milestone 2B; Italian and broad quality validation remain open.

- Define typed recognition inputs and outputs: language/script, printed/handwritten mode, page or region image, source coordinate transform, selected engine, engine version/model identifier, raw text, region geometry, and review flags.
- Inspect and adapt existing Tesseract, PaddleOCR, Kraken, and Medusa adapters. Route by language and text type using locally installed models; report unavailable engines cleanly.
- Preserve coordinates in the original page frame when regions are cropped, resized, or deskewed. Keep original image and historical reference text immutable.
- Use preprocessing variants as controlled candidates. Apply cheap screening and fallback only where justified; never choose a candidate using ground-truth text at runtime.
- Separate recognition confidence from verified accuracy and mark uncertain/disagreeing results for review.
- Add bounded concurrency and model lifecycle controls that respect the 16 GB RAM / 2 GB VRAM host; avoid loading redundant large models per request.

**Exit criteria:** focused tests cover routing, fallback failure handling, source-coordinate mapping, provenance, and representative French/Spanish/Italian printed inputs; service works offline with available assets.

## Milestone 5A: Security, authentication and backend completion

**Status (2026-12-14): implemented and locally verified.** See [MILESTONE_5A_REPORT.md](MILESTONE_5A_REPORT.md) and the [security/frontend API contract](docs/security-and-frontend-api.md).

- Added scrypt password hashing, opaque revocable sessions, expiry, CSRF, Redis-backed login throttling, controlled one-time administrator bootstrap, account activation/deactivation and explicit project membership roles.
- Protected project, document, page/image, recognition, extraction, evidence, review, job and audit routes; project/document list responses are membership scoped. Legacy projects were not assigned memberships.
- Recorded authenticated reviewer user/email in audit events, introduced repeated list-item locators such as `people[0].name`, preserved raw field predictions/evidence, invalidated record approval after edits, and retained optimistic version checks.
- Added PostgreSQL append-only audit trigger and requester identity on processing jobs; migration `6a0f74c2bd31` applied additively.
- Actual small-fixture guideline runtime tests cover digital PDF, scanned PDF via installed local OCR, DOCX paragraphs/tables, JSON schema, upload limits, safe filenames and malformed input. No new model or dependency was installed.
- Focused suite: 27 passed, one Starlette/httpx deprecation warning; local scanned-PDF OCR took about 27 seconds and returned nonempty text.

Remaining: separate restricted runtime DB credentials from migration ownership before claiming resilience to a compromised DB credential; run authenticated browser end-to-end upload/render/OCR/review checks against the Milestone 5B UI; validate nested repeated-object descendants and multi-instance item ordering with representative client documents. These are follow-on hardening tasks.

## Milestone 5B: Premium frontend and complete application interface

**Status (2026-12-14): implemented and locally verified.** See [MILESTONE_5B_REPORT.md](MILESTONE_5B_REPORT.md).

- Added the React/TypeScript/Vite application, cookie/CSRF-aware typed API client, protected routing, project and role scoped navigation, dashboards, project/membership administration, document upload and processing controls.
- Added source page viewing with exact stored geometry overlays, recognition provenance, dynamic guideline/schema authoring, explicit template approval, processing job controls, record search and paginated exploration, evidence-linked human review, audit history, and account administration.
- Added same-origin local API proxy, install lockfile, API contract documentation for the membership/original-guideline routes, focused frontend tests, and responsive accessible visual styles.
- Extraction controls require extraction permission and completed non-empty recognition. The UI reports unsupported handwriting segmentation rather than sending a request that cannot run. Confidence is labeled as a model score, and geometry is never approximated.
- Production frontend build passed; 5 frontend tests passed; backend compile and test results are recorded in the report.

Remaining: run authenticated browser end-to-end checks with a provisioned administrator/reviewer account; add a secure baseline-segmentation upload/selection workflow; add server-side job history for cross-device browsing. Verified and draft exports were delivered in Milestone 6.

## Milestone 6: Dynamic Excel generation, client template mapping and bulk export

**Status (2026-12-14, verified 2026-12-15): implemented and locally verified.** See [MILESTONE_6_REPORT.md](MILESTONE_6_REPORT.md), [exports-api.md](docs/exports-api.md) and [bulk-upload-capacity.md](docs/bulk-upload-capacity.md).

- Added schema-driven XLSX generation, approved-value-only verified mode, explicitly labeled draft mode, client workbook upload and approved mappings, project/document/selected-record scopes, optional evidence/issues/summary worksheets, formula-injection-safe cell writing, and protected file downloads.
- Export jobs persist requester, record/template versions, include/exclude counts and status. Jobs run on the existing Redis/PostgreSQL worker and recover after worker restarts. New workbooks use write-only generation and record rows are loaded in database pages.
- Added Export Center for worksheet/header selection, mappings, column naming/order, mode selection, blank handling, opt-in worksheets, filename, job progress and history.
- Verified by 33 passing backend tests, 6 passing export tests, 6 passing frontend tests, a passing TypeScript check and a passing production build. Generated XLSX files were inspected for values and worksheet structure. Synthetic 100, 1,000 and 10,000 record generation was already measured without OCR/LLM inference. The live PostgreSQL/Redis services are available and Alembic is at `8b73c91ad440`.
- The upload path was audited; current limits and whether 1,000-file selection constitutes supported bulk ingestion are documented rather than described as unlimited.

Remaining: export is bounded by local disk availability and client workbook feature support; there is no retention/cleanup policy or durable batch-upload manifest. Representative production workbooks and records should be exercised before relying on advanced Excel features.

## Milestone 7B: High-performance processing, resource optimization and recovery

**Status (2026-12-15): implemented and verified locally.** See [MILESTONE_7B_REPORT.md](MILESTONE_7B_REPORT.md).

- Additive stage checkpoints, retry metadata and durable item/batch claims.
- Bounded document-level concurrency and measured CPU/RAM/disk/GPU/VRAM throttling.
- Individual item cancellation/retry and worker restart recovery.
- Real batch monitoring and Export Center batch selection.
- Reproducible sequential versus parallel synthetic upload benchmark; real inference throughput remains a separately approved test.

## Milestone 7C: Advanced historical recognition, routing and extraction accuracy

**Status (2026-12-15): implemented and locally verified.** See [MILESTONE_7C_REPORT.md](MILESTONE_7C_REPORT.md).

- Added measured page-quality assessment and six historical preprocessing profiles.
- Added profile-aware routing, persisted engine alternatives and recognition disagreement summaries.
- Added persisted extraction validation summaries and real/verified-ground-truth-gated CER/WER/field metrics.
- Frontend displays quality, profile, alternatives and validation data using real backend responses.
- Real 9-document benchmark completed; no accuracy claim was made without verified ground truth.

## Milestone 8A: Unified client processing workflow

**Status: implemented; focused regression tests and a persisted-result export integration test passed. Fresh multi-document inference remains unverified.** See [MILESTONE_8A_REPORT.md](MILESTONE_8A_REPORT.md).

- Unified project workflow connects bulk image/PDF/TIFF selection, guideline interpretation, dynamic schema approval, client workbook upload/mapping, persistent batch processing, progress/review links, and protected batch-scoped Excel downloads.
- Existing batch and export workers, APIs, authorization, templates, evidence/review services and workbook mapping are reused. Approved guideline/template versions and the client workbook mapping are snapshotted for the batch; no migration was required.
- Verification: 43 backend tests, 7 frontend tests, TypeScript, production build, compileall and PostgreSQL/Redis checks passed. Alembic current/head is `2b3c4d5e6f7a`.
- Remaining: fresh authenticated 3–5-document browser run; 1,000-file end-to-end processing is not verified; advanced Excel extensions may not survive openpyxl.

Before moving to the next milestone, prioritize the remaining Milestone 7 DB credential separation and authenticated upload-to-review checks, validate Italian/handwriting and baseline-segmentation paths, and run a fresh small inference workflow. Do not equate upload measurements with inference throughput.

## Milestone 7A: Large-scale document ingestion and automated batch processing

**Status (2026-12-15): implementation complete; staged verification is in progress.** See [MILESTONE_7A_REPORT.md](MILESTONE_7A_REPORT.md) and [bulk-upload-capacity.md](docs/bulk-upload-capacity.md).

- Added additive PostgreSQL batch and batch-item tables, resumable individual streamed uploads, checksum duplicate detection, configurable limits and Redis upload-slot protection.
- Added batch create/list/detail/items/start/resume/cancel/retry APIs and authorized project history.
- Added batch worker coordination for rendering, preprocessing, recognition and extraction using existing services.
- Added frontend batch selection, folder selection, bounded status display, duplicate policy, start/cancel/retry controls and server batch history.
- Batch Excel export scope is integrated with the existing export engine.
- 1,000-image AI inference throughput remains unverified; staged synthetic upload measurements and focused public-document processing will be reported separately.

## Milestone 7: Representative OCR validation and production hardening

- Run the reusable benchmark runner on small representative French, Spanish, Italian, and handwriting splits only where valid references exist; reuse existing Spanish results and do not repeat full completed experiments.
- Validate Italian printed routing and handwriting model candidates before assigning production defaults.
- Exercise cancellation between pages on a multi-page job and measure CPU/RAM throughput at configured worker limits.
- Verify source geometry on cropped/resized inputs and complete API result-schema tests for all engine outputs.
- Keep language identity, training overlap, alignment, and full-page limits explicit in benchmark summaries.

## Milestone 8: Reusable validation runners

- Replace duplicated benchmark orchestration with a shared runner/config while preserving existing dataset manifests and result artifacts.
- Support language, dataset split, engine/model, preprocessing, PSM/layout mode, worker count, and batch size as explicit recorded configuration.
- Validate image/reference checksums and annotation geometry before inference; report language-group counts and failures.
- Add resumable per-sample checkpoints, deterministic aggregation (CER/WER/exact matches), timing, environment/model hashes, disagreement lists, and machine-readable summaries.
- Provide representative screening mode first; require explicit invocation for full validation datasets.
- Consolidate French printed, Spanish printed, Italian printed, and handwriting checks only where valid references and independent splits exist.

**Exit criteria:** cached results are reused only when input, model, engine, and configuration hashes match; screening runner completes on a small representative selection; no experiment overwrites source material.

## Milestone 9: Authenticated review workflow validation

**Status: core interface delivered in Milestone 5B.** Remaining authenticated browser workflow checks are tracked above.

- Run authenticated browser checks for project navigation, document upload, job polling, source geometry, schema mappings, repeated-field review, approval and audit history.
- Add OCR text correction only after an authenticated backend correction endpoint records reviewer identity and preserves immutable machine output.
- Capture dashboard, schema studio and evidence-review screenshots once a local reviewer/admin session and browser automation driver are provisioned.

**Exit criteria:** a reviewer can process a sample document end-to-end and changes persist with source evidence.

Milestone 6 delivered the dynamic XLSX export previously listed as Milestone 9. OCR transcription editing remains unavailable because the backend has no correction endpoint; it must be implemented with authenticated audit semantics before the UI can offer it.

## Operational constraints

- Prefer existing local environments and model files; avoid large downloads and dependency replacement.
- Do not use external AI services for client documents without explicit approval.
- Do not modify source datasets, annotations, model assets, or benchmark outputs in place.
- Keep benchmark reports explicit about split provenance, possible training overlap, language verification, geometry, and page-level limits.
- At each milestone update `PROJECT_STATE.md` with changed files, commands, actual verification results, limitations, and the next milestone.
