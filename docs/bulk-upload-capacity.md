# Current bulk document upload capacity

Audit date: 2026-12-14; source and implementation verified 2026-12-15. This describes the existing Milestone 5B upload path, not a claim of tested 1,000-file ingestion capacity.

| Limit or behavior | Current implementation |
|---|---|
| Per-file size | 100 MB, checked while the backend copies 1 MB chunks; the frontend applies the same per-file limit. |
| Document formats | PDF, JPG/JPEG, PNG, TIF/TIFF and WebP; extension and file content are checked. |
| Files per request | One file per multipart request. There is no batch upload endpoint. |
| Frontend batch count | The picker supports multiple selection and has no explicit selected-file count cap. It sends each file sequentially. The local status list retains only 20 entries for display, while the upload loop continues through the selection. |
| Total selected batch bytes | No aggregate batch-size limit; each file is checked separately. |
| Upload concurrency | One upload request at a time in the current frontend. |
| PDF pages | Upload itself does not impose a page count. Rendering rejects PDFs above 500 pages. |
| Rendered image dimensions | Renderer limit is 50,000,000 pixels per page/frame. This is checked during rendering, not an aggregate upload quota. |
| Disk capacity | No preflight free-space or project quota check. Storage errors are reported when writes fail. |
| Duplicate handling | No content-hash deduplication. Each upload gets a new UUID and is stored as another document. |
| Processing queue | Upload saves the source synchronously. Recognition/extraction are separate per-document jobs in PostgreSQL with Redis notifications; the worker defaults to four concurrent jobs and allows 1–6. |

**Is selecting 1,000 images supported?** The HTML input does not reject a 1,000-file selection by count, but this is not a reliable bulk-ingestion capability: uploads are sequential individual requests, aggregate bytes and free disk are not bounded, there is no batch-level progress/retry object on the server, and this volume has not been tested. The interface should not promise 1,000-file batch ingestion. A project can contain many documents, and the new export worker handles existing extraction records without loading their source images.

## Recommended next ingestion work

Add a bounded server-side batch manifest with aggregate-byte and file-count limits, duplicate detection policy, disk-space/quota checks, resumable per-file status and an explicit ingestion job. Keep the existing 100 MB, 500-page and 50 MP limits unless representative operations justify reviewed changes.
