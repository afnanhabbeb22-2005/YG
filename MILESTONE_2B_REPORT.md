# Milestone 2B Report — Runtime Integration and End-to-End Verification

Date: 2026-12-14 (Asia/Calcutta)
Project: `D:\YG\YG1\historical-document-ai`

## Summary

The real local recognition stack is operational with the existing Windows PaddleOCR environment, Windows Tesseract installation, WSL Kraken environment, PostgreSQL, Redis, FastAPI, and a persistent Redis-backed worker. No packages were installed and no models were downloaded. Public benchmark images were used; no client data left the machine.

## Infrastructure and database

- Started the existing services with `docker compose up -d`; both `historical_postgres` and `historical_redis` are healthy.
- Preserved the existing Compose volumes: `historical-document-ai_postgres_data` and `historical-document-ai_redis_data`. No reset, volume deletion, or database recreation occurred.
- Verified backend connections to PostgreSQL at `127.0.0.1:5432` and Redis at `127.0.0.1:6379`.
- Database was initially at `784458bf7505`. Applied `b7196d12c034` to add `recognition_results`, then `c5a28d7416ef` to add the unique processing-job idempotency key. The database now reports `c5a28d7416ef` as current.
- Verified `recognition_results.page_id → document_pages.id`, `recognition_results.job_id → processing_jobs.id`, and the unique `processing_jobs.idempotency_key` index.

Commands used:

```powershell
docker compose up -d
docker compose ps --all
& '.\models\.venv-paddle\Scripts\python.exe' -c "import paddle,paddleocr; print(paddleocr.__version__,paddle.__version__)"
wsl.exe --list --verbose
wsl.exe --distribution Ubuntu-24.04 --user affu --exec /home/affu/historical-ai-envs/kraken/bin/python -c "import importlib.metadata as m,torch,PIL; print(m.version('kraken'),torch.__version__,PIL.__version__)"
```

Run from `backend`:

```powershell
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m app.worker --concurrency 2
```

## Runtime configurations and actual inference

| Engine | Runtime used | Actual local result |
|---|---|---|
| Tesseract | `models/tesseract/tesseract.exe`, `models/tesseract_best`; version 5.5.3.20260724 | Existing French page crop produced 2,014 plain-text characters. On the saved Spanish empty-primary example, plain-text `spa` at PSM 7 returned empty while a separately retained TSV alternative contained `De Sicilia con poder`. |
| PaddleOCR recognition-only | `models/.venv-paddle/Scripts/python.exe`; PaddleOCR 3.2.0, PaddlePaddle 3.2.0; `latin_PP-OCRv5_mobile_rec` | French printed crop: `PROVINCE`, score 0.9952. Spanish printed crop: `Núm. 28`, score 0.9902. These scores are model confidence, not accuracy. |
| PaddleOCR full-page | Same isolated environment; `PP-OCRv5_mobile_det` plus recognition model | On `FRA_002.png`, detection produced 34 candidate regions and 32 nonempty outputs. The image is handwritten; this verifies the detection/inference path only, not printed or page-level accuracy. |
| Kraken HTR | WSL `Ubuntu-24.04`, user `affu`, `/home/affu/historical-ai-envs/kraken/bin/python`; Kraken 6.0.3, Torch 2.7.1 CPU, Pillow 13.0.0 | Loaded McCATMuS and recognized the existing French page using its automatic baseline segmentation: 38 lines, 1,819 output characters, average line confidence 0.9415. Line polygons, baselines, and confidence scores were preserved. |

Paddle’s bridge uses structured JSON request/response files in a unique project temp directory. One isolated process retains both local models; Paddle stdout/log output cannot corrupt the protocol. The WSL bridge uses the configured Ubuntu distribution, Linux user, and interpreter instead of the default Docker Desktop distro or generic `python3`; its worker caches loaded Kraken models.

## FastAPI and worker end-to-end tests

Using `FastAPI.TestClient`, the live PostgreSQL database, Redis, and a separate `python -m app.worker --concurrency 2` process:

1. Created/reused the test project **Milestone 2B Public Benchmark Verification**.
2. Uploaded public French printed, French handwriting, and Spanish printed benchmark images through the upload API.
3. Rendered all three documents and preprocessed the French printed and handwriting pages.
4. Queued recognition jobs and retrieved status and results through the job/page APIs.
5. French printed route selected PaddleOCR and persisted `PROVINCE` with page geometry and review status.
6. Spanish fallback route observed empty Tesseract plain text, retained the TSV text as a separate alternative, selected PaddleOCR, and persisted `De Sicilia\ncon poder` with both engine attempts.
7. French handwriting route selected Kraken/McCATMuS and persisted all line predictions and geometry.
8. Repeated identical submissions reused the same idempotent job. A page result survived fault-injected failure and worker restart; retry retained the same recognition-result ID and text.
9. A queued job was cancelled. A worker later consumed its stale Redis notification without changing the cancelled state.

The database currently contains three public benchmark documents, four persisted recognition results, and one cancelled recognition job under the test project. These test records and originals remain available in local storage for inspection. The source dataset, model files, annotations, and benchmark outputs were not modified.

One handwriting attempt failed before inference because the temporary segmentation copy was first placed at the wrong relative path. The same job was retried after copying the existing segmentation JSON under the configured storage root and then completed successfully. This setup error and recovery are included here rather than counted as a successful first attempt.

## Background jobs and optimization

- Added a Redis list queue backed by PostgreSQL `ProcessingJob` rows. No Celery installation was needed; the existing Redis Python dependency is used.
- Worker command: `python -m app.worker --concurrency 4` from `backend`; accepted concurrency is 1–6. A Redis lease prevents multiple dispatchers. Queued rows are rescanned after missed Redis notifications, and a new dispatcher recovers running jobs left by an expired worker lease.
- Added deterministic idempotency, atomic job claiming, page checkpoints/progress, retry/resume, cancellation between pages, error reporting, and duplicate-message protection.
- Recognition concurrency defaults to four slots. Tesseract subprocesses use one OpenMP thread; Paddle uses four CPU threads and batches detected text regions; Kraken uses four CPU threads. Paddle/Kraken model processes are reused. Existing generated preprocessing variants and completed page results are reused.
- The worker was exercised at concurrency 2 for integration testing; a worker `--once` invocation also verified it skipped a cancelled stale queue item and recovered a fault-injected running job.

## Tests and verification

```powershell
.\.venv\Scripts\python.exe -m compileall -q app tests benchmark_recognition.py paddle_bridge.py kraken_bridge.py
.\.venv\Scripts\python.exe -m pytest -q tests\test_recognition.py tests\test_recognition_api.py
.\.venv\Scripts\python.exe -m alembic current
```

- Compilation: passed.
- Focused automated tests: **7 passed**. They cover routing, fallback handling, no fabricated output, coordinate transforms, bundled model selection, unsupported default HTR language handling, OpenAPI routes, and unknown-job behavior. The installed Starlette/httpx test client emits one deprecation warning.
- API/database/worker integration: actual and completed as described above; separate from mocked/unit tests.
- Model inference: actual Paddle recognition-only, Paddle full-page detection, Tesseract, and Kraken inference completed as described above.
- PostgreSQL and Redis connectivity: passed; migration state and relationships verified.

## Files changed

- Runtime engines: `backend/app/services/ocr/{contract,model_router,recognition_service,tesseract_engine,paddle_engine,kraken_engine,job_service}.py`, `backend/paddle_bridge.py`, `backend/kraken_bridge.py`.
- Worker and API: `backend/app/worker.py`, `backend/app/api/recognition.py`, `backend/app/schemas/recognition.py`, `backend/app/main.py`.
- Persistence: `backend/app/database/models.py`, `backend/migrations/versions/b7196d12c034_recognition_results.py`, `backend/migrations/versions/c5a28d7416ef_recognition_job_queue.py`.
- Benchmark/tests/docs: `backend/benchmark_recognition.py`, `backend/tests/test_recognition.py`, `backend/tests/test_recognition_api.py`, `docs/recognition-api.md`, `PROJECT_STATE.md`, `DEVELOPMENT_ROADMAP.md`, and this report.

## Remaining blockers and next milestone

- Italian printed quality and Spanish/Italian handwriting models remain experimental and unvalidated; default McCATMuS inference requires an explicit experimental model choice outside French.
- The full-page Paddle smoke used a handwriting page. Representative printed full-page and document-layout validation still need a small, appropriate public set.
- Cancellation has been tested while queued; cancellation during active multi-page inference and large-batch throughput/memory limits have not been measured.
- Benchmark language identity, training overlap, reference alignment, and full-page validity remain unverified in the saved Spanish dataset. Existing benchmark metrics remain diagnostic, not production approval.
- The worker and model subprocesses were stopped after verification; three empty per-run directories remain under `storage/temp/paddle_bridge`. Cleanup was rejected by workspace policy, and no active recognition processes remain.

**Recommended next milestone:** representative multilingual validation and production hardening, followed by the human-review and dynamic extraction workflows. Reuse the new benchmark runner and existing Spanish artifacts; do not repeat the completed 950-region experiment.
