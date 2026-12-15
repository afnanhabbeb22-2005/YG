# Historical Document AI

Local-first historical document processing with multilingual OCR/HTR, guideline-driven extraction and evidence-based human review.

## Run the application

Start from the project root and use separate terminals for the API, worker and frontend:

```powershell
docker compose up -d
```

```powershell
cd backend
.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

```powershell
cd backend
.venv\Scripts\python.exe -m app.worker --concurrency 4
```

```powershell
cd frontend
npm install
npm run dev -- --host 127.0.0.1
```

Open **http://127.0.0.1:5173/**. Vite proxies `/api` and `/health` to FastAPI on port 8000.

There is no default user. For a new database, create the initial administrator from `backend`:

```powershell
.venv\Scripts\python.exe -m app.bootstrap_admin ADMIN_EMAIL
```

The command prompts for a password and refuses to create another initial account if a user already exists. Administrators activate additional accounts and assign project memberships in the application. Existing projects are not automatically assigned to users.

## Unified client workflow

Select or create a project, then open **Client workflow** in its sidebar. Choose a folder or multiple historical document files, upload/select client guidelines and an XLSX template, interpret and explicitly approve the dynamic extraction schema, then inspect and approve the workbook mapping. **Start Processing** uploads the selected files to a persistent batch and queues the existing local processing worker. Monitor progress and review items in that screen; after the batch reaches a terminal state, generate and download a draft or verified client workbook. Draft output is unverified. Partial batches require explicit confirmation before export. Existing Documents, Guideline Studio, Records and Export Center pages remain available.

## Frontend checks

```powershell
cd frontend
npm test
npm run build
```

## Backend checks

```powershell
cd backend
.venv\Scripts\python.exe -m compileall -q app
.venv\Scripts\python.exe -m pytest -q tests
```

API contracts and authentication setup: [security and frontend API](docs/security-and-frontend-api.md), [export API](docs/exports-api.md), [bulk upload capacity](docs/bulk-upload-capacity.md). Milestone reports: [M2B](MILESTONE_2B_REPORT.md), [M3](MILESTONE_3_REPORT.md), [M4](MILESTONE_4_REPORT.md), [M5A](MILESTONE_5A_REPORT.md), [M5B](MILESTONE_5B_REPORT.md), [M6](MILESTONE_6_REPORT.md), [M7C](MILESTONE_7C_REPORT.md), [M8A](MILESTONE_8A_REPORT.md). Current state and roadmap: [PROJECT_STATE.md](PROJECT_STATE.md), [DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md).
