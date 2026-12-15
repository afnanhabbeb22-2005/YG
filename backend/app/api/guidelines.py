from uuid import UUID
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from app.database.connection import get_db
from app.database.models import ExtractionAuditEvent, Guideline, Project
from app.services.extraction.guideline_ingestion import ingest_guideline
from app.services.storage import storage_service

router = APIRouter(prefix="/api", tags=["Guidelines"])

@router.get("/guidelines/{guideline_id}/download")
def download_guideline(guideline_id: UUID, db: Session = Depends(get_db)):
    row = db.get(Guideline, guideline_id)
    if not row or not row.storage_path:
        raise HTTPException(404, "Guideline original not found")
    path = storage_service.get_file_path(row.storage_path)
    if not path.is_file():
        raise HTTPException(404, "Guideline original is unavailable")
    media_type = {".pdf": "application/pdf", ".txt": "text/plain; charset=utf-8", ".json": "application/json"}.get(path.suffix.lower(), "application/octet-stream")
    return FileResponse(path, filename=row.original_filename or "guideline", media_type=media_type,
                        content_disposition_type="inline" if path.suffix.lower() == ".pdf" else "attachment")

@router.post("/projects/{project_id}/guidelines/upload", status_code=201)
async def upload_guideline(project_id: UUID, title: str = Form(...), file: UploadFile = File(...),
                           db: Session = Depends(get_db)):
    project = db.get(Project, project_id)
    if not project:
        await file.close(); raise HTTPException(404, "Project not found")
    if not title.strip():
        await file.close(); raise HTTPException(422, "Guideline title is required")
    row = await ingest_guideline(db, project, title.strip(), file)
    db.add(ExtractionAuditEvent(project_id=project.id, guideline_id=row.id, action="guideline_uploaded",
        new_value={"guideline_id": str(row.id), "version": row.version,
                   "filename": row.original_filename, "checksum_sha256": row.checksum_sha256},
        new_status="active", evidence=[]))
    try: db.commit()
    except Exception:
        db.rollback()
        from app.services.storage import storage_service
        storage_service.get_file_path(row.storage_path).unlink(missing_ok=True)
        raise
    db.refresh(row)
    return row

