# Milestone 7A — Large-scale document ingestion and batch processing

Date: 2026-12-15 (Asia/Calcutta)

## Implemented

- Persistent `bulk_upload_batches` and `bulk_upload_items` PostgreSQL tables.
- Project and authenticated creator ownership; project-scoped batch APIs.
- Individual 1 MB streamed uploads with atomic temporary writes and `os.replace`.
- Configurable 100 MB individual file, 2,000-file batch, 20 GB aggregate batch, 3-upload concurrency and 10 GB free-disk defaults.
- SHA-256 duplicate detection within a project, including existing documents.
- Default duplicate reporting and explicit intentional duplicate preservation.
- Idempotent repeated manifest-index uploads.
- Batch list/detail/item pagination, start/resume/cancel/retry controls and individual item retry.
- Worker coordination over existing document rendering, preprocessing, recognition and extraction services.
- Batch restart recovery and Redis queue wake-ups.
- Export request support for `batch_id`, linking eligible extraction records to batch documents.
- Frontend batch/folder selection, bounded status display, server batch history and batch controls.

## Migration

- Alembic head: `9c1d2e3f4a5b`
- Migration status: applied additively to the existing PostgreSQL database.
- The migration preserves existing projects, documents, recognition, extraction and export records.

## Verification

- Backend full suite: **35 passed**, one existing Starlette/httpx deprecation warning.
- Focused bulk/export suite: **8 passed**.
- Frontend Vitest: **6 passed**.
- Frontend TypeScript check: passed.
- Frontend production build: passed.
- Backend compileall: passed.
- Synthetic staged runner: [backend/benchmark_bulk_ingestion.py](backend/benchmark_bulk_ingestion.py).

## Actual upload limits

| Setting | Default |
|---|---:|
| Maximum individual file | 100 MB |
| Maximum logical batch | 2,000 files |
| Maximum aggregate batch | 20 GB |
| Maximum simultaneous uploads | 3 |
| Minimum free disk reserve | 10 GB |
| PDF pages | 500 |
| TIFF frames | 500 |
| Rendered image pixels | 50 MP per page/frame |

Limits are configurable through backend settings/environment variables.

## Performance results

Measured staged synthetic upload benchmark, with database and uploaded files rolled back after completion:

| Stage | Elapsed | Uploaded unique | Duplicate | Failed |
|---:|---:|---:|---:|---:|
| 10 | 1.060 s | 10 | 0 | 0 |
| 100 | 7.851 s | 90 | 10 | 0 |
| 500 | 38.819 s | 400 | 100 | 0 |
| 1,000 | 79.296 s | 500 | 500 | 0 |

No OCR or LLM inference was invoked during staged upload/registration tests.

## Remaining limitations

- Full 1,000-document recognition/extraction throughput is not yet verified.
- Running inference interruption is not falsely claimed as supported; queued cancellation is distinct and active item status is preserved.
- The batch processor currently coordinates one document at a time.
- Engine-specific concurrency tuning and memory-usage telemetry remain follow-on work.
- Browser uploads are resumable at the manifest level, but a browser refresh does not automatically discover and resubmit failed items.
- Individual item cancellation endpoint is not yet exposed; batch cancellation is supported.
- A durable batch-level export action can use `batch_id`, but UI export integration should remain explicit in the existing Export Center.

## Changed files

- Backend models and migration
- Bulk API and processor
- Worker integration
- Export batch scope
- Authentication authorization
- Frontend document/bulk workflow
- Bulk and export tests
- Load benchmark and project documentation
