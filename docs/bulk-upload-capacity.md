# Current bulk document upload capacity

Audit date: 2026-12-15. Milestone 7A adds a persistent bulk-ingestion manifest and staged upload benchmark. A 1,000-file logical batch is supported by the backend contract, but full 1,000-image recognition/extraction throughput remains a staged/approval-gated load test.

| Limit or behavior | Current implementation |
|---|---|
| Per-file size | Configurable `MAX_UPLOAD_SIZE_MB`, default 100 MB. The backend validates actual streamed bytes in 1 MB chunks. |
| Document formats | PDF, JPG/JPEG, PNG, TIF/TIFF and WebP; extension and file content are checked. |
| Logical batch file count | Configurable `BULK_MAX_FILES`, default 2,000. |
| Files per request | One streamed file per multipart request. A logical batch is identified by `batch_id`. |
| Frontend batch count | Multiple selection and folder selection are supported. 2,000 files is the UI safety cap per batch and status display is bounded to 20 entries. |
| Total selected batch bytes | Configurable `BULK_MAX_AGGREGATE_SIZE_MB`, default 20,000 MB. Actual received byte sums are checked by the backend. |
| Upload concurrency | Configurable `BULK_MAX_CONCURRENT_UPLOADS`, default 3. Redis-backed slot counting prevents excess simultaneous uploads. |
| PDF pages | Upload itself does not impose a page count. Rendering rejects PDFs above 500 pages. |
| Rendered image dimensions | Renderer limit is 50,000,000 pixels per page/frame. This is checked during rendering, not an aggregate upload quota. |
| Disk capacity | Configurable `BULK_MIN_FREE_DISK_GB`, default 10 GB reserve. Atomic temp writes and `os.replace` are used. |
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

**Is selecting 1,000 images supported?** The backend supports 1,000-file logical batches and the frontend can submit them with three concurrent resumable individual requests. This is ingestion support, not yet proof of 1,000-image recognition/extraction throughput. Full OCR/LLM capacity requires staged measured inference testing.

## Recommended next ingestion work

Add a bounded server-side batch manifest with aggregate-byte and file-count limits, duplicate detection policy, disk-space/quota checks, resumable per-file status and an explicit ingestion job. Keep the existing 100 MB, 500-page and 50 MP limits unless representative operations justify reviewed changes.
