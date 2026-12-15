# Milestone 5A — Security, authentication and backend completion

**Status:** implemented and locally verified on 2026-12-14.

## Delivered

- User accounts, scrypt password hashes, opaque cookie sessions, 12-hour expiry, logout/revocation, account activation/deactivation, CSRF validation, Redis login throttling, `/api/auth/me`, and a one-time interactive administrator bootstrap. No default credentials were added.
- Explicit administrator/project manager/reviewer/viewer permissions. Existing project membership is opt-in; no legacy project was assigned to ordinary users. Protected API routes resolve document/page/job/result identifiers back to their owning project, and project/document listings are membership scoped.
- Authenticated review identity stored as both reviewer user ID and email in audit events. Corrected fields invalidate existing record approval. Repeated list-object child fields receive locators such as `people[0].name`, and reviewer updates remain version-checked.
- Processing-job requester IDs and a PostgreSQL trigger rejecting audit event `UPDATE`/`DELETE` operations.
- Frontend/API documentation for cookies/CSRF, project roles, memberships, documents/images, jobs, guideline/template approval, evidence, review and audit. The frontend and export remain out of scope.
- Small actual guideline ingestion checks for digital PDF, scanned PDF, DOCX paragraphs/table rows and JSON schemas, plus file-size, filename and parse-error checks.

## Migration and verification

- Applied additive Alembic migration `6a0f74c2bd31` to PostgreSQL; `alembic current` reported it as head. Existing project/document/recognition/extraction records were preserved.
- `python -m compileall -q app tests` — passed.
- `python -m pytest -q tests --disable-warnings` — **27 passed**, one Starlette/httpx deprecation warning.
- Database-backed tests exercised login success/failure, expired and revoked sessions, logout, user activation/deactivation, CSRF failures, explicit membership, cross-project 404s, denied viewer mutations, reviewer attribution, repeated-item review, stale writes, and database rejection of audit updates.
- Existing recognition and extraction regression tests passed. Synthetic digital PDF, DOCX and JSON guidelines were ingested through the existing local parser/service. A generated scanned PDF was rendered and OCRed using the already-installed local model; nonempty OCR text was returned in about 27 seconds. These are small synthetic smoke fixtures, not broad guideline/layout validation.
- No model downloads, dependency installs, external services or confidential documents were used.

## Changed files

- Auth and permissions: `backend/app/services/auth.py`, `backend/app/api/auth.py`, `backend/app/bootstrap_admin.py`, `backend/app/config.py`, `backend/app/main.py`.
- Persistence and job provenance: `backend/app/database/models.py`, `backend/migrations/versions/6a0f74c2bd31_auth_membership.py`, `backend/app/services/ocr/job_service.py`, `backend/app/services/extraction/job_service.py`.
- Authorization scope and reviewer/repeated-item handling: `backend/app/api/projects.py`, `backend/app/api/documents.py`, `backend/app/api/recognition.py`, `backend/app/api/extraction.py`, `backend/app/api/extraction_review.py`, `backend/app/services/extraction/service.py`.
- Tests: `backend/tests/test_auth_security.py`, `backend/tests/test_guideline_formats.py`, and updates to `test_extraction_review.py`, `test_extraction_service.py`, `test_recognition_api.py`.
- Docs/state: `docs/security-and-frontend-api.md`, `docs/extraction-api.md`, `PROJECT_STATE.md`, `DEVELOPMENT_ROADMAP.md`, and this report.

## Limitations and blockers

- The PostgreSQL application credential currently owns the schema. A DB owner/superuser can disable the trigger or modify rows directly; a restricted runtime role separated from migration ownership is required for stronger database-credential isolation.
- Set `AUTH_COOKIE_SECURE=true` for HTTPS production deployments. Production CORS and trusted proxy configuration must be set for the deployed frontend/gateway.
- Repeated review locators are stable within an extraction result; deeper nested repeated descendants and order changes between separate re-extractions need representative validation.
- The scanned PDF check used one synthetic French page and the existing local OCR runtime. It does not establish OCR accuracy or replace broader PDF security/layout testing.

**Next milestone:** representative OCR validation and deployment hardening, followed by the document/review viewer using the published API contract.
