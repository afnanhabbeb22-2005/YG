# Authentication, permissions and frontend API contract

All protected routes use the FastAPI API under `/api`. There is no default account. Initialize the first account once with `cd backend; .venv\Scripts\python.exe -m app.bootstrap_admin ADMIN_EMAIL`; the command prompts for a password and refuses to run if any user already exists. Later accounts are created by an administrator and start inactive. An administrator must activate the account and assign project memberships explicitly. Existing projects have no automatic memberships.

## Browser authentication

- `POST /api/auth/login` body: `{ "email": "reviewer@example.org", "password": "…" }`. Returns `{ user, csrf_token, expires_at }`. It sets an HttpOnly `hdai_session` cookie and a readable `hdai_csrf` cookie. Session lifetime is 12 hours (configurable up to 24 hours); only SHA-256 hashes of the opaque session and CSRF tokens are stored.
- For every `POST`, `PUT`, `PATCH` and `DELETE` using the session, send `X-CSRF-Token` with the `csrf_token` value returned by login (the value must also match the CSRF cookie). `SameSite=Strict` is set on both cookies.
- `GET /api/auth/me` returns `{ user, permissions, projects }`. Each project entry is `{ project_id, project_name, role, permissions }`.
- `POST /api/auth/logout` requires the CSRF header, revokes the server-side session and deletes both cookies.
- Login attempts are rate-limited in Redis by client address and account for 15 attempts per 15 minutes. If Redis is unavailable, login fails with 503.
- Configure `AUTH_COOKIE_SECURE=true` behind HTTPS. The default is false for local HTTP development. Production deployments must also set appropriate HTTPS, trusted-proxy and secret-management configuration.

## Roles

| Role | Capabilities |
|---|---|
| Administrator | Global project access, user activation, project membership assignment, all project actions |
| Project manager | Project read/manage; document upload/process; guideline/template management; recognition and extraction; record review/approval; audit read; export creation and downloads |
| Reviewer | Project/document/recognition/guideline/record/audit read; field review and record approval |
| Viewer | Read-only project/document/image/recognition/guideline/record/audit access |

Administrators manage accounts with `GET/POST /api/auth/users` and `PATCH /api/auth/users/{user_id}/activation`. They view project assignments with `GET /api/auth/projects/{project_id}/memberships`, manage one membership with `PUT /api/auth/projects/{project_id}/memberships/{user_id}` body `{ "role": "project_manager|reviewer|viewer" }`, or remove it with `DELETE` on that path. These mutations require the CSRF header. The API never grants access because a user knows a project or document UUID; missing membership returns 404 to hide project existence.

## Project and document workflow

The actual endpoints used by the viewer and workflow client are:

| Operation | Endpoint |
|---|---|
| List visible projects | `GET /api/projects` |
| Read/update project | `GET/PATCH /api/projects/{project_id}` |
| List visible documents | `GET /api/documents?project_id=…` |
| Upload document | `POST /api/documents/upload` multipart `project_id`, `file` |
| Read/download original | `GET /api/documents/{document_id}` and `/download` |
| Render and list pages | `POST /api/documents/{document_id}/render`; `GET /api/documents/{document_id}/pages` |
| Read page/image | `GET /api/pages/{page_id}` and `/image` |
| Read regions/images | `GET /api/pages/{page_id}/regions`, `/crop-preview`, `/regions/{region_number}/image` |
| Read/serve preprocessing variants | `GET /api/pages/{page_id}/variants` and `/variants/{variant_name}` |
| Queue recognition/status/results | `POST /api/documents/{document_id}/recognize`; `GET /api/jobs/{job_id}`, `/api/documents/{document_id}/recognition`, `/api/pages/{page_id}/recognition` |
| Resume/cancel | `POST /api/jobs/{job_id}/resume`; `DELETE /api/jobs/{job_id}` |

Image responses are authorized by resolving page → document → project in PostgreSQL. Clients use the API image URLs above; they do not receive filesystem paths. The returned image geometry is in the source page frame as stored with recognition/evidence results.

## Guidelines, extraction and review

- Upload a guideline: `POST /api/projects/{project_id}/guidelines/upload` multipart `title`, `file` (PDF, DOCX, TXT or JSON; maximum 30 MB). Read the extracted text/rules with `GET /api/guidelines/{guideline_id}` and download/open the original with `GET /api/guidelines/{guideline_id}/download`. Digital PDF text, DOCX paragraphs/table rows, and validated JSON schemas are parsed locally. Empty scanned PDF pages use the installed local OCR models for up to 20 pages when the project language is French, Spanish or Italian.
- Create/list/read guidelines: `POST/GET /api/projects/{project_id}/guidelines`, `GET /api/guidelines/{guideline_id}`. Interpret a proposal with `POST /api/guidelines/interpret` body `{guideline_id, template_name}`. The response has `approved:false`; interpretation never approves a template.
- Create/list/approve templates: `POST/GET /api/projects/{project_id}/templates`, `POST /api/templates/{template_id}/approve`.
- Queue extraction: `POST /api/documents/{document_id}/templates/{template_id}/extract`; poll `GET /api/jobs/{job_id}` and `GET /api/extraction-jobs/{job_id}/results`.
- Browse records: `GET /api/projects/{project_id}/records` supports document/template/status/language/query and pagination filters. `GET /api/extraction-results/{result_id}` returns the current record with machine values, alternatives, evidence references and review status.
- Review a field: `POST /api/extraction-results/{result_id}/fields/{field_id}/review` with an action and `expected_version`. Repeated object instances use stable result-local locators such as `people[0].name`. Record submit/approve/reject/reopen uses `POST /api/extraction-results/{result_id}/review`, also with `expected_version`.
- Workspace counts/documents and audit: `GET /api/projects/{project_id}/workspace/documents`, `/workflow-summary`, `/audit-events`.
- Every review event records the authenticated user ID and email; the client cannot supply an identity. Correcting a field returns an approved/submitted/rejected record to `in_review`. Stale writes return 409. Approval requires resolved required fields and never treats OCR confidence as verified accuracy.

## Security implementation and limits

Passwords use OpenSSL-backed `hashlib.scrypt`; session and CSRF tokens are cryptographically random opaque values. The project database migration is additive and preserves existing rows. `extraction_audit_events` has a PostgreSQL trigger rejecting updates and deletes. A database owner or superuser can disable/remove the trigger or directly alter data; privileged maintenance is outside this application-level guarantee. The same database credential currently owns application tables, so production should separate migration ownership from the restricted runtime role before claiming protection against a compromised database credential.

Dynamic verified/draft XLSX generation, client workbook mappings, asynchronous export jobs and protected downloads are implemented. See [exports-api.md](exports-api.md) for request formats and safety limits. Viewer and reviewer roles do not receive export permissions; project managers and administrators do.
