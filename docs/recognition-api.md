# OCR / HTR API

Recognition is local and unverified. Confidence is an engine score, not verified accuracy. Original page files and machine output are kept separately from later review corrections.

## Start a document job

After rendering the uploaded document, call `POST /api/documents/{document_id}/recognize`:

```json
{
  "language": "fr",
  "text_mode": "printed",
  "quality": "clear",
  "batch_size": 1
}
```

`language` accepts `fr`, `es`, or `it`; `text_mode` accepts `printed` or `handwritten`. An optional `engine` (`tesseract`, `paddleocr`, `kraken`) and `model` override routing. A `segmentation_paths` object maps page numbers to storage relative paths for baseline-segmented Kraken handwriting input. Paths are resolved within the configured storage root.

`model` selects an already-installed Tesseract traineddata code (or combination such as `fra+frm`), a Paddle recognition-model directory beneath `models/paddleocr/official_models`, or a local Kraken model. Model selection never downloads assets.

The endpoint returns HTTP 202 with `job_id`, queued status, and progress. Jobs are persisted in PostgreSQL and signalled through the Redis `recognition:jobs` list. Run a worker from `backend` with `python -m app.worker`; it atomically claims queued work and scans PostgreSQL to recover queue notifications lost during a Redis interruption. Page results checkpoint into `recognition_results`. Repeating an identical request for the same document/config reuses its idempotency key. `POST /api/jobs/{job_id}/resume` requeues failed/cancelled jobs and skips completed pages. `DELETE /api/jobs/{job_id}` cancels queued work or requests cancellation between page units. Query status with `GET /api/jobs/{job_id}`. Read outputs with `GET /api/pages/{page_id}/recognition` or `GET /api/documents/{document_id}/recognition`.

## Provisional routing

- French clear print: local PaddleOCR, with Tesseract fallback when the prediction is empty or the engine fails.
- French degraded print: Tesseract `fra`, then alternative `fra+frm` only for an empty/failed primary prediction.
- Spanish print: Tesseract `spa` at PSM 7; on empty/failed output use PaddleOCR; if still empty, retry Tesseract on grayscale with 10px padding at PSM 7 then PSM 13. This follows the saved accelerated experiment; it does not use confidence or reference text to choose among nonempty candidates.
- Italian print: PaddleOCR with Tesseract fallback. This route remains experimental.
- French handwriting: Kraken with McCATMuS and page-specific baseline segmentation. The default McCATMuS route refuses Spanish/Italian without an explicit model selection; those combinations remain experimental and require review.

Every result is flagged for human review. The `raw_predictions` array records all attempted engines, raw engine payloads, model IDs, versions, confidence scores, errors, and geometry. Tesseract word boxes and Paddle text-region boxes are stored in page coordinates when the request uses an offset crop.

Milestone 7C adds persisted page-quality assessment at `POST /api/pages/{page_id}/quality`, preprocessing profiles in the page-preprocessing request, profile-aware recognition routing and `GET /api/documents/{document_id}/recognition/comparison`. Quality and layout values include measurement methods. Handwriting and layout predictions remain unknown when reliable data is unavailable. Engine comparisons preserve alternatives and disagreement counts; they do not synthesize missing text.

## Local model configuration

The Windows bundle is discovered under `models/`. Optional overrides are `TESSERACT_EXE` and `TESSDATA_DIR`. Paddle runs through `models/.venv-paddle/Scripts/python.exe` (`PADDLE_PYTHON` override), observed at PaddleOCR/PaddlePaddle 3.2.0. Its persistent worker caches detection and recognition models and uses JSON request/response files in `storage/temp/paddle_bridge` so runtime logs cannot corrupt the protocol. Kraken defaults to `Ubuntu-24.04`, user `affu`, and `/home/affu/historical-ai-envs/kraken/bin/python`; override with `KRAKEN_WSL_DISTRO`, `KRAKEN_WSL_USER`, and `KRAKEN_WSL_PYTHON`. Observed versions are Kraken 6.0.3, Torch 2.7.1 CPU, and Pillow 13.0.0. The persistent WSL worker caches loaded models and closes when the worker shuts down. Kraken requires a valid per-page baseline segmentation JSON.

The Redis-backed worker uses the existing Redis client and PostgreSQL job table; it adds no dependency. Run `python -m app.worker --concurrency 4` from `backend` (valid range 1–6); a Redis lease prevents a second dispatcher. Tesseract subprocesses use one OpenMP thread and at most four concurrent recognition slots by default, Paddle uses four CPU threads with batched text regions, and Kraken uses four CPU threads in its persistent WSL worker. PostgreSQL is the source of truth; Redis is a wake-up queue with queued-row reconciliation and restart recovery.

## Reusable benchmark runner

Run `python benchmark_recognition.py <manifest.json> --output <report.json>`. A manifest contains a `samples` array; each sample has `sample_id`, `image_file`, `reference_text`, and optionally `language`, `text_mode`, and `model`. The runner stores a sidecar checkpoint and resumes only matching sample image/reference hashes and runner configuration. It reports CER/WER, engine provenance, failures, and the mandatory review flag. It never writes into the source manifest or uses references for runtime selection.
