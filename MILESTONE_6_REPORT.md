# Milestone 6 — Dynamic XLSX export

Date: 2026-12-14, verification continued 2026-12-15 (Asia/Calcutta)

## Delivered

- Added schema-driven workbook generation with ordered/user-labeled columns, required schema-field checks, nested/repeated-field paths, stable record/document ID columns, Unicode, raw historical spellings, leading-zero strings, negative numeric values, and text-preserved historical dates.
- Added verified and draft modes. Verified mode only includes human-approved records, excludes unresolved rows with status counts, and writes only individually reviewed/edited field values (accepted missing/illegible states remain blank or use explicit markers). Draft mode includes unresolved data and can include issue/evidence worksheets.
- Added protected `.xlsx` template upload, worksheet/header selection, unapproved field suggestions, explicit reusable mapping approval, configurable starting row, preservation of ordinary cell styles/unrelated sheets, separate protected original download, and separate output files.
- Added project, document and unique selected-record scopes, deterministic sorting, duplicate ID rejection, persistent asynchronous job status/retry, paged database reads, write-only new workbook generation, worker restart recovery, protected downloads, and export requester/record/template version provenance in the job record and audit log.
- Added the project manager Export Center with record selection, mode, client workbook mapping, dynamic column name/order editing, blank handling, opt-in sheets, filename, progress, history and retry/download actions.
- Added `openpyxl==3.1.5` to the backend dependency manifest; that version was already present in the local backend environment. No dependency/model download was performed.
- Added additive migration `8b73c91ad440` for project workbook mappings and export jobs; applied to the local PostgreSQL database.

## Verification

- 2026-12-15 infrastructure verification: Docker PostgreSQL 16 and Redis 7.4 containers are running and healthy; PostgreSQL TCP and Redis `PING` pass; Alembic current/head is `8b73c91ad440`.
- 2026-12-15 backend: **33 tests passed** in the full suite and **6 export tests passed** in the focused suite; `compileall` passed. The only warning is the existing upstream Starlette/httpx `TestClient` deprecation warning.
- 2026-12-15 frontend: **6 Vitest tests passed**; `npx tsc -b --pretty false` passed; `npm run build` passed.
- Added retained public-data integration coverage in `backend/tests/test_exports.py`: a live persisted `FRA_VAL_001_REF_001.png` recognition/extraction chain (`PROVINCE`) was exported through a temporary project manager and `worker.execute`, downloaded over the protected route, and inspected as an XLSX. The test checked the `Records`, `Evidence` and `Processing summary` worksheets and rolled back all database changes.

- Authenticated export integration test: project manager uploaded an XLSX, inspected headers, approved a mapping, queued a verified export, excluded a machine-draft record, ran through the existing worker handler, and downloaded the workbook. It verified cell values, preserved unrelated sheets and manager-only export access. A draft test included both records and an issue sheet. Test-created database rows and files were rolled back/isolated.
- Existing public-data integration smoke: used `FRA_VAL_001_REF_001.png` and its already-persisted OCR/HTR and extraction result; authenticated as a temporary project manager inside a rolled-back test transaction; queued a draft export, ran `worker.execute`, opened the XLSX, verified one record plus the processing-summary sheet, and downloaded it through the protected route (HTTP 200). No OCR/LLM inference was repeated and no persistent user/job was created.
- Synthetic write-only workbook measurements (including eight synthetic fields and record/document ID columns; workbook reopened and row count verified):

| Records | Generation time | XLSX size |
|---:|---:|---:|
| 100 | 0.059 s | 10,065 bytes |
| 1,000 | 0.355 s | 53,494 bytes |
| 10,000 | 3.412 s | 485,360 bytes |

These timings measure local workbook generation and verification, not database query or HTTP transfer time. The generator streams rows to openpyxl; each worker reads records in pages of 400.

## Bulk upload audit

The current frontend accepts multiple files without an explicit count cap, but uploads one file per request sequentially. Each file is at most 100 MB; formats are PDF/JPG/JPEG/PNG/TIF/TIFF/WebP. There is no total batch-byte limit, free-disk check, duplicate detection or server-side batch manifest; the frontend status list displays only the latest 20 entries. PDFs/images are checked at render time for a 500-page/frame cap and 50 MP per rendered page. Thus, 1,000-file selection is not a validated/reliable bulk ingestion capability. Full details: [bulk-upload-capacity.md](docs/bulk-upload-capacity.md).

## Limits and follow-up

- Client workbook files are limited to `.xlsx`, 20 MB compressed / 150 MB expanded / 2,000 ZIP members / 2 million worksheet cells. At the original Milestone 6 implementation, formula cells and VBA macros were rejected. Milestone 8A now retains trusted formulas outside mapped destinations and rejects mappings that would overwrite formula or merged-cell destinations. Macros, pivots, slicers, advanced drawings and some extensions are unsupported and may not survive; test a copy first.
- Generated files remain in private local storage with no retention/cleanup policy or disk quota. Disk-full errors become failed jobs.
- A project has one template mapping slot per uploaded workbook; each mapping is snapshotted in export job configuration, but there is no separate mapping-version history screen.
- Export processing shares the existing worker pool with recognition/extraction; there is no cancellation endpoint for exports. Retry reuses the captured record versions and fails safely if source records changed.
- The local benchmark covers workbook generation, not sustained concurrency or database-to-XLSX latency on a 1,000-image project.

## Commands

```powershell
cd backend
.venv\Scripts\python.exe -m alembic upgrade head
.venv\Scripts\python.exe -m pytest -q tests
.venv\Scripts\python.exe benchmark_export.py
.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
.venv\Scripts\python.exe -m app.worker --concurrency 4
```

```powershell
cd frontend
npm test
npm run build
npm run dev -- --host 127.0.0.1
```

Open `http://127.0.0.1:5173/`. The first administrator is initialized using the existing `app.bootstrap_admin` command; no default account was created.
