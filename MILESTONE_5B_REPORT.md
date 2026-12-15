# Milestone 5B — Frontend implementation report

Date: 2026-12-14 (Asia/Calcutta)

## Delivered

- React 19, TypeScript and Vite frontend with a typed API service, cookie/CSRF session handling, protected routing, project-aware navigation, responsive design system and lazy-loaded application pages.
- API-backed dashboard, project creation/list/detail, admin membership management, document multi-upload and progress, search/filter, render/recognize/extract controls, document inspection and page viewer.
- Guideline version/source management, original PDF retrieval, schema proposal, dynamic nested/repeating schema editor, advanced JSON editor, draft save and explicit approval.
- Processing job polling with cancellation/resume, record search and pagination, evidence-linked split review, dynamic fields, reviewer actions, version-conflict handling and audit history, plus account activation/deactivation UI.
- The evidence viewer uses stored source-image dimensions and evidence coordinates for SVG overlays, supports image variants, page navigation, zoom, fit, pan and fullscreen, and marks missing geometry without estimating it.
- Small supporting API changes: administrator membership listing and authorized original-guideline download. Contracts are documented in `docs/security-and-frontend-api.md`.

## Verification performed

- `cd frontend; npm install --package-lock-only --ignore-scripts` — passed; 0 reported vulnerabilities.
- `cd frontend; npm run build` — passed; TypeScript compilation and Vite production bundle completed.
- `cd frontend; npm test` — passed, 2 files / 5 tests (API cookies/CSRF and repeated schema locators; evidence-coordinate transformations and malformed-geometry behavior).
- `cd backend; .venv\Scripts\python.exe -m compileall -q app` — passed.
- `cd backend; .venv\Scripts\python.exe -m pytest -q tests` — **27 passed** in 32.56 seconds; one upstream Starlette/httpx `TestClient` deprecation warning.
- Local Vite dev server served the frontend at `http://127.0.0.1:5173/` with HTTP 200. With local FastAPI running behind the Vite proxy, `/health` returned `healthy` with PostgreSQL and Redis connected; `/api/auth/me` returned the expected HTTP 401 without a session.
- Earlier local recognition/extraction inference and database workflow checks are recorded in `PROJECT_STATE.md` and the Milestone 2B–4 reports. No new benchmark or client-document upload was run for this frontend milestone.

## Verification not performed

No authenticated browser end-to-end workflow or screenshots were produced. This workspace has no provisioned admin account, and no browser automation runtime was available. No persistent user or membership was created solely for this check. Use the documented interactive `app.bootstrap_admin` command to initialize the first administrator, then grant memberships before testing protected project workflows.

## Known limitations

- Handwriting recognition needs a baseline-segmentation file, but the secure API has no upload/selection route. The frontend disables that action and explains why.
- The backend does not expose OCR transcription correction, so OCR text is inspectable but not editable in this UI.
- The job screen tracks job IDs recently submitted by the current browser; there is no server-side per-user job-history listing endpoint.
- Excel export is not implemented. It is not represented as an available action.
- Full authenticated browser verification and screenshot review at desktop/mobile sizes remain follow-up work.

## Start locally

1. Start infrastructure: `docker compose up -d` from the project root.
2. Start FastAPI from `backend`: `.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000`.
3. Start the Redis-backed processing worker in another `backend` terminal: `.venv\Scripts\python.exe -m app.worker --concurrency 4`.
4. Start the frontend in `frontend`: `npm run dev -- --host 127.0.0.1`.
5. Open `http://127.0.0.1:5173/`. Initialize the first administrator once from `backend` using `.venv\Scripts\python.exe -m app.bootstrap_admin ADMIN_EMAIL`; it prompts for a password and creates no default credentials.

Production frontend build: `cd frontend; npm run build`.
