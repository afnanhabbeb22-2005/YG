# Current bulk document upload capacity

Audit date: 2026-12-15. The unified Milestone 8A client workflow uses the existing persistent bulk-ingestion manifest, streamed per-file endpoint, upload slot limit, and staged batch worker.

| Limit or behavior | Current implementation |
|---|---|
| Per-file size | Configurable `MAX_UPLOAD_SIZE_MB`, default 100 MB. The backend validates actual streamed bytes in 1 MB chunks. |
| Document formats | PDF, JPG/JPEG, PNG, TIF/TIFF and WebP; extension and file content are checked. |
| Logical batch file count | Configurable `BULK_MAX_FILES`, default 2,000. |
| Files per request | One streamed file per multipart request. A logical batch is identified by `batch_id`. |
| Frontend batch count | Multiple selection and folder selection are supported. The unified client workflow caps selection at 2,000 files and reports per-file upload state (first 20 details) plus aggregate progress. |
| Total selected batch bytes | Configurable `BULK_MAX_AGGREGATE_SIZE_MB`, default 20,000 MB. Actual received byte sums are checked by the backend. |
| Upload concurrency | Three concurrent upload requests in the UI; configurable `BULK_MAX_CONCURRENT_UPLOADS`, default 3. Redis-backed slot counting prevents excess simultaneous uploads. |
| PDF pages / TIFF frames | Upload validation rejects PDFs above 500 pages and multi-frame TIFFs above 500 frames. |
| Image pixels | Maximum 50,000,000 pixels per image/page/frame, checked at upload validation or rendering. |
| Disk capacity | Configurable `BULK_MIN_FREE_DISK_GB`, default 10 GB. Upload is rejected when free space is below this reserve; the check does not reserve the entire estimated batch size. |
| Duplicate handling | SHA-256 is calculated from streamed bytes within the authorized project. Default is `record_duplicate`; `allow_duplicate` creates intentional separate documents. |
| Processing queue | Batches use PostgreSQL history plus Redis wake-up queue and reuse existing document rendering, preprocessing, recognition, extraction and Excel services. |

## Milestone 7B processing controls

| Setting | Default |
|---|---:|
| `BATCH_MAX_CONCURRENT_DOCUMENTS` | 2 |
| `BATCH_MAX_CONCURRENT_RENDER` | 2 |
| `BATCH_MAX_CONCURRENT_PREPROCESS` | 2 |
| `BATCH_MAX_CONCURRENT_OCR` | 1 |
| `BATCH_MAX_CONCURRENT_EXTRACTION` | 1 |
| `PROCESS_CPU_MAX_PERCENT` | 85 |
| `PROCESS_RAM_MAX_PERCENT` | 85 |
| `PROCESS_DISK_MIN_GB` | 10 |
| `PROCESS_GPU_MAX_PERCENT` | 85 |
| `PROCESS_VRAM_MAX_PERCENT` | 85 |
| `PROCESS_QUEUE_MAX_DEPTH` | 100 |

Stage-level claims and retry metadata are stored in PostgreSQL. GPU, VRAM and CPU telemetry are measured locally where available; unavailable telemetry is reported as unavailable rather than invented.

**Is selecting 1,000 images supported?** The unified screen accepts a 1,000-file selection when each file and combined batch remain within configured limits, and uses three concurrent requests to the persistent batch API. The prior 7A synthetic 1,000-upload run measured ingestion, not OCR/LLM. A 1,000-file unified workflow was not re-run in Milestone 8A; reliable end-to-end processing at that size and AI throughput remain unverified.

## Recommended next ingestion work

Run staged unified-flow ingestion and inference capacity tests with realistic payload sizes, retry/restart scenarios and disk headroom monitoring before promising sustained 1,000-file processing. Keep the existing 100 MB, 500-page/frame and 50 MP limits unless representative operations justify reviewed changes.
