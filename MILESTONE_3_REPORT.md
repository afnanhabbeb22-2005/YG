# Milestone 3 — Dynamic guideline-based extraction

**Status (2026-12-14):** core local extraction, persistence and API flow implemented and exercised. This is a focused functional milestone, not a production accuracy evaluation.

## Implemented

- Dynamic recursive Pydantic schema for arbitrary field definitions, required/optional values, scalar types, nested objects, repeated lists, instructions and constraints.
- Project-scoped guideline versions and template versions; templates remain unusable until explicit approval. Natural-language guideline interpretation uses local Ollama and returns a proposal only.
- Hybrid extraction service with configurable schema-label/regex/date/number rules and Ollama adapter. Source and guideline text are supplied as untrusted data. Model output is parsed into a canonical shape, validated, and grounded against exact source excerpts belonging to the same document.
- Field results retain raw and normalized values separately, page/source IDs, available recognition geometry, issues, extraction method and model provenance. Results are never human-verified automatically. Missing and ambiguous values remain visible; ambiguous numeric dates are not normalized.
- Additive `extraction_results` migration `d27c6fa18a01`; extraction jobs use existing `ProcessingJob`, Redis queue, worker lease/recovery, cancellation and status routes. Extraction can be resumed through the existing jobs API.
- Guideline/template management, interpretation, approval, queue and results endpoints documented in [extraction-api.md](docs/extraction-api.md).

## Verification

- `python -m compileall -q app tests` — passed.
- `python -m pytest -q tests/test_extraction_service.py tests/test_recognition.py tests/test_recognition_api.py` — **13 passed**, one existing Starlette/httpx deprecation warning.
- `python -m alembic upgrade head` — applied `d27c6fa18a01` to the existing PostgreSQL database; existing recognition rows were preserved.
- Actual local Ollama inference with installed `qwen3-vl:2b-instruct` on public reference text `PROVINCE` returned raw and normalized `PROVINCE`, with exact quote evidence and source/page IDs. The reference file `datasets/historical_benchmark/independent_validation/regions/FRA_VAL_001/REF_001.gt.txt` contains `PROVINCE`. This one field is a smoke check, not an accuracy claim.
- FastAPI/TestClient→PostgreSQL→shared worker execution→results API exercised against existing public document `FRA_VAL_001_REF_001.png`. Guideline/template creation, approval, extraction enqueue, completed status and result retrieval all returned expected HTTP statuses; persisted record included `PROVINCE`, recognition geometry `[1,4,81,23]`, and matching page/source IDs. One earlier call with a less specific heading description returned a missing field; the subsequent call returned supported evidence. This demonstrates why each client's schema and extraction output require review.

## Changed files

- `backend/app/schemas/extraction.py`
- `backend/app/services/extraction/{__init__,llm_provider,service,job_service}.py`
- `backend/app/api/extraction.py`, `backend/app/main.py`, `backend/app/worker.py`, `backend/app/api/recognition.py`
- `backend/app/database/models.py`
- `backend/migrations/versions/d27c6fa18a01_extraction_results.py`
- `backend/tests/test_extraction_service.py`
- `docs/extraction-api.md`, `PROJECT_STATE.md`, `DEVELOPMENT_ROADMAP.md`

## Limitations and next work

- Recognition currently stores page-level text and aggregate geometry. Field evidence links to recognition-result/page IDs and available aggregate geometry; line-specific bounding boxes are not yet mapped to arbitrary extracted spans.
- Multiple logical records are accepted from model output, but duplicate/conflicting candidate adjudication and deep per-item evidence attribution for nested/repeated structures need broader tests.
- PDF/DOCX guideline ingestion, authentication/authorization, reviewer correction/audit endpoints, and final export remain future work. Ollama timeouts or malformed output fail closed to missing/unsupported fields; availability and model behavior must be monitored locally.
- Italian/historic multilingual extraction quality, large-document context selection, cancellation during inference, and throughput have not been benchmarked.

**Next milestone:** extraction review and audit workflows: line-level evidence association, repeated-record/conflict validation, reviewer edits with immutable model output, and representative multilingual guidelines validated against independently established field references.
