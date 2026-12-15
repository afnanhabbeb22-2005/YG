# Milestone 4 — Evidence validation and human review backend

**Status: backend workflow implemented; production use remains blocked on authentication/authorization and broader validation.** Local components and PostgreSQL were used. No external inference, model download, database reset or benchmark rewrite occurred.

## Delivered

- **Guideline ingestion:** PDF, DOCX, TXT and structured JSON upload; generated storage names; preserved originals; SHA-256, source metadata and warnings; 30 MB upload ceiling. Digital PDF text is page-indexed. Blank/scanned PDF pages invoke existing local OCR if the project language is fr/es/it, at most 20 pages. DOCX tables remain in document order with row/cell source references. ZIP expansion/path checks, macro rejection and XML DTD/entity rejection protect DOCX parsing. Embedded images, comments, footnotes and endnotes are reported as warnings rather than silently interpreted.
- **Evidence:** extraction context prefers OCR line/region spans when geometries exist and falls back explicitly to page-level spans. Results retain document/page/recognition IDs, native source region ID when present, an addressable raw-prediction pointer, exact quote, geometry/polygon only when stored, coordinate frame, image dimensions when readable, OCR engine/model/version and exact/normalized/ambiguous validation state. Evidence can cite several lines/pages. Values without matching source text become unsupported; repeated quotations become ambiguous. Missing model evidence is attached only when the exact candidate occurs in stored source text.
- **Conflicts and validation:** different OCR texts with the same region geometry become reviewer candidates; duplicate extracted records are retained and flagged. Raw text and normalized values stay separate. Dates, scalar types, enum/range constraints, nested fields, required values and explicit missing exceptions are validated. Confidence does not select between conflicting values.
- **Review and audit:** field actions include approve, edit, reject, missing, illegible, ambiguous, select candidate and reopen. Record actions include submit, approve, reject and reopen with enforced transitions. Approvals require reviewer dispositions and template-permitted, explicitly acknowledged missing exceptions. Edits require a current optimistic version and source evidence; stale writes return 409. Every guideline/template/review change writes an audit event in the same transaction. Normal APIs expose audit reads only.
- **Workspace APIs:** project documents, paginated/filterable/searchable extraction records, review summaries, failed-job counts and audit history. New template versions create new extraction history rather than overwriting earlier results. Existing Redis worker, idempotency, cancellation and resume behavior are reused.
- **Frontend contract:** [extraction-api.md](docs/extraction-api.md) describes endpoints, states, evidence fields, validation errors, pagination, review workflow and security limitations.

## Migrations and verification

- `d27c6fa18a01`: extraction results (Milestone 3).
- `f41d9a72c6b3`: guideline checksum/source metadata, result review state/version and audit table.
- `4cb58f2f0ab1`: audit-to-guideline reference. PostgreSQL reports `4cb58f2f0ab1 (head)`; migrations were additive and existing recognition rows were preserved.
- `python -m compileall -q app tests` — passed.
- `python -m pytest -q tests/test_extraction_service.py tests/test_extraction_evidence.py tests/test_extraction_review.py tests/test_guideline_ingestion.py tests/test_recognition.py tests/test_recognition_api.py` — **21 passed**, one existing Starlette/httpx deprecation warning.
- Review API/DB test exercises corrected field value, evidence validation, submit/approve transitions, stale-version rejection, audit read, project record search and workflow summary inside a rolled-back transaction. This tests persistence semantics without leaving a synthetic approved record in the benchmark project.
- DOCX parser tests cover paragraph/table retention and archive path traversal rejection. Actual API upload smoke of a TXT guideline returned HTTP 201 and a SHA-256 checksum; the original upload and audit row remain stored. The upload is named `smoke.txt` under the public Milestone 2B test project.
- Existing public OCR/API document and result data remained intact. Existing recognition regression tests pass.

## Actual local model validation

Samples and manually checked expected fields were deliberately small; these results are diagnostics, not production accuracy estimates.

| Runtime / source | Fields checked | Outcome | Runtime |
|---|---:|---|---:|
| `qwen3-vl:2b-instruct`, Spanish periodical text from public independent-validation GT lines (`Moreno_026_1_001`, `_002`, `_004`) | 3 | `issue_number=28`, `title=LA GRAN VICTORIA`, `event_year=1571`; **3/3 supported exact values and 3/3 exact evidence quotes** after deterministic numeric type normalization. Inputs were the existing reference transcripts, not OCR output. | 23.52 s |
| `qwen3-vl:2b-instruct`, French handwritten public document’s stored Kraken transcript, name field | 1 | Model returned `Mouillet` while manual inspection of the image/context identified `Vercruitz` as the cited person. The quote `Mouillet` occurs repeatedly, so evidence validation marked it ambiguous and withheld normalization. **0/1 exact field match; no silent acceptance.** | 6.78 s |
| `qwen3-vl:4b-instruct`, same French transcript, three contextual fields | 3 | All three returned missing; **0/3 supported**. | 66.05 s |

The Spanish smoke establishes extraction over three multilingual source spans and three field types, but it is a text-transcript evaluation rather than OCR-to-record validation. French results expose a significant contextual weakness in both installed models. The production path correctly leaves these unresolved for review. No new model is recommended for download as part of this milestone.

## Security and remaining gaps

- **Authentication and authorization are absent.** Review, approval, document and project APIs are not protected by user identity or roles. Audit `reviewer_identity` is intentionally null; no client-supplied label is trusted. Approval flags are therefore not proof of authenticated reviewer identity and must not be used for production authorization/export.
- Audit is append-only through application routes, but database administrators can alter rows; no DB trigger or restricted DB role enforces immutability.
- Scanned PDF OCR fallback is implemented but was not exercised on an uploaded scanned guideline. DOCX path traversal and schema-JSON validation are tested; digital PDF file-upload parsing and malformed-PDF cases still need focused tests.
- Recognition adapters expose line geometry inconsistently; page/region fallback remains necessary. Cropped/resized coordinate transforms are passed through from existing recognition output but were not newly validated for every engine.
- Complex nested/repeating field review, duplicate-record adjudication, conflicting alternative selection, and ambiguous/missing exception approval have unit coverage only in part. In particular, repeated list-item review needs indexed field-instance addressing.
- There is no reviewer image viewer, audit retention/deletion workflow, authenticated project isolation, or frontend. These are blockers to a professional production rollout.

## Changed files

- Models and migrations: `backend/app/database/models.py`, migrations `f41d9a72c6b3` and `4cb58f2f0ab1`.
- Guideline ingestion/API: `backend/app/services/extraction/guideline_ingestion.py`, `backend/app/api/guidelines.py`, `backend/app/api/extraction.py`.
- Evidence/review/records: `backend/app/services/extraction/{service,job_service,llm_provider}.py`, `backend/app/api/extraction_review.py`, `backend/app/schemas/extraction.py`, `backend/app/main.py`.
- Tests: `backend/tests/test_extraction_{service,evidence,review}.py`, `backend/tests/test_guideline_ingestion.py`.
- Documentation/state: `docs/extraction-api.md`, `PROJECT_STATE.md`, `DEVELOPMENT_ROADMAP.md`, this report.

**Recommended next milestone:** add authenticated project membership and reviewer roles first; then complete indexed review of nested/repeated fields, exercise scanned-PDF OCR and service restart recovery, and broaden independent French/Spanish/Italian extraction validation before treating approvals as production-verified.
