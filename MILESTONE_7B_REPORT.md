# Milestone 7B — High-performance processing, resource optimization and recovery

Date: 2026-12-15 (Asia/Calcutta)

## Implemented

- Additive stage-checkpoint, retry, durable claim and batch metric database fields.
- Bounded document-level batch concurrency with configurable defaults suitable for 16 GB Windows hosts.
- Resource telemetry for CPU, RAM, process RSS, disk, GPU utilization and VRAM.
- Safe throttling gates when measured thresholds are exceeded.
- PostgreSQL item leases and exponential retry metadata.
- Individual batch-item cancellation and retry APIs.
- Worker restart recovery for expired item and batch leases.
- Real batch monitoring API for counts, stages, retry count, measured resources, queue depth and worker availability.
- Batch scope in the Export Center.
- Reproducible sequential versus parallel synthetic upload benchmark runner.

## Migration

- Alembic head: `6f4a7b8c9d0e`
- Migration status: applied additively.
- Existing 7A and earlier records are preserved.

## Resource defaults

| Setting | Default |
|---|---:|
| `BATCH_MAX_CONCURRENT_DOCUMENTS` | 2 |
| Render concurrency | 2 |
| Preprocess concurrency | 2 |
| OCR concurrency | 1 |
| Extraction concurrency | 1 |
| CPU threshold | 85% |
| RAM threshold | 85% |
| Disk reserve | 10 GB |
| GPU threshold | 85% |
| VRAM threshold | 85% |

## Verification

- Migration `6f4a7b8c9d0e` applied successfully.
- Focused bulk/export suite: **8 passed**.
- Full backend suite: **36 passed**.
- Frontend Vitest: **6 passed**.
- Frontend TypeScript check passed.
- Frontend production build passed.
- Resource snapshot test will verify measured/available telemetry fields.
- Full backend and frontend suites run after the final implementation pass.

## Performance

The new `benchmark_bulk_parallel.py` runner measures actual HTTP upload and database registration throughput at 1 and 3 concurrent upload operations. It does not simulate OCR or extraction throughput. Use `--include-1000` only after confirming resources and execution time.

Existing Milestone 7A ingestion measurements remain valid and separate: 1,000 synthetic uploads completed in 79.296 seconds with no HTTP failures.

Measured staged synthetic upload benchmark:

| Files | Sequential | 3 concurrent | Improvement |
|---:|---:|---:|---:|
| 10 | 0.955 s | 0.307 s | 3.1x |
| 50 | 4.409 s | 1.514 s | 2.9x |
| 100 | 8.641 s | 2.891 s | 3.0x |
| 250 | 21.952 s | 7.454 s | 2.9x |
| 500 | 39.865 s | 14.975 s | 2.7x |

All staged runs had zero HTTP failures. These are database/upload-registration measurements, not OCR or extraction throughput.

## Remaining limitations

- A full real OCR/HTR/extraction benchmark was not run for 10–1,000 documents.
- GPU telemetry depends on `nvidia-smi`; unavailable GPU/VRAM fields are explicitly reported unavailable.
- Running inference is not forcibly interrupted by item cancellation.
- External API rate-limit controls remain limited because the application uses local inference.
- Stage-specific worker pools are bounded at the document orchestration level; engine internals may apply existing concurrency controls.

## Changed files

- Database models and `6f4a7b8c9d0e` migration
- `app/services/resource_monitor.py`
- `app/services/bulk_processor.py`
- `app/worker.py`
- `app/api/bulk.py`
- Frontend document bulk dashboard and Export Center batch selector
- Resource, concurrency and monitoring tests
- `benchmark_bulk_parallel.py`
- Project state, roadmap and bulk capacity documentation
