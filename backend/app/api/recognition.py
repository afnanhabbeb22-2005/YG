from uuid import UUID

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.database.models import Document, DocumentPage, ProcessingJob, RecognitionRecord, User
from app.services.auth import get_current_user
from app.schemas.recognition import RecognitionRequestSchema
from app.services.ocr.job_service import recognition_job_service
from app.services.extraction.job_service import extraction_job_service
from app.database.connection import redis_client

router = APIRouter(prefix="/api", tags=["OCR / HTR Recognition"])


@router.post("/documents/{document_id}/recognize", status_code=status.HTTP_202_ACCEPTED,
             summary="Queue recognition for every rendered page")
def recognize_document(document_id: UUID, payload: RecognitionRequestSchema, db: Session = Depends(get_db),
                       requester: User = Depends(get_current_user)):
    if db.get(Document, document_id) is None:
        raise HTTPException(404, "Document not found")
    config = payload.model_dump()
    job = recognition_job_service.enqueue_document(db, document_id, config, requester.id)
    return {"job_id": str(job.id), "document_id": str(document_id), "status": job.status,
            "progress": job.progress, "current_stage": job.current_stage,
            "error_message": job.error_message}


@router.post("/jobs/{job_id}/resume", summary="Resume an incomplete recognition job")
def resume_job(job_id: UUID, db: Session = Depends(get_db)):
    job = db.get(ProcessingJob, job_id)
    if job is None:
        raise HTTPException(404, "Processing job not found")
    if job.status == "completed":
        return {"job_id": str(job.id), "document_id": str(job.document_id), "status": job.status,
                "progress": job.progress, "current_stage": job.current_stage}
    if job.job_type == "recognition":
        job = recognition_job_service.enqueue_existing(db, job)
    elif job.job_type == "extraction":
        if job.status in {"running", "cancel_requested"}:
            raise HTTPException(409, f"Cannot resume a job in {job.status} state")
        job.status, job.current_stage, job.error_message = "queued", "queued", None
        job.completed_at = None
        db.commit()
        try:
            redis_client.lpush(extraction_job_service.QUEUE, str(job.id))
        except Exception:
            pass
    else:
        raise HTTPException(409, "Unsupported processing job type")
    return {"job_id": str(job.id), "document_id": str(job.document_id), "status": job.status,
            "progress": job.progress, "current_stage": job.current_stage, "error_message": job.error_message}


@router.delete("/jobs/{job_id}", summary="Cancel a queued or running recognition job")
def cancel_job(job_id: UUID, db: Session = Depends(get_db)):
    job = db.get(ProcessingJob, job_id)
    if job is None:
        raise HTTPException(404, "Processing job not found")
    if job.status == "queued":
        job.status, job.current_stage = "cancelled", "cancelled"
        job.completed_at = datetime.now(timezone.utc)
    elif job.status == "running":
        job.status, job.current_stage = "cancel_requested", "cancel_requested"
    elif job.status not in {"cancelled", "cancel_requested"}:
        raise HTTPException(409, f"Cannot cancel a job in {job.status} state")
    db.commit()
    return {"job_id": str(job.id), "status": job.status, "current_stage": job.current_stage}


@router.get("/jobs/{job_id}", summary="Get processing status")
def get_processing_status(job_id: UUID, db: Session = Depends(get_db)):
    data = recognition_job_service.status(db, job_id)
    if data is None:
        raise HTTPException(404, "Processing job not found")
    job, count = data
    return {"job_id": str(job.id), "document_id": str(job.document_id), "status": job.status,
            "progress": job.progress, "current_stage": job.current_stage,
            "error_message": job.error_message, "created_at": job.created_at,
            "started_at": job.started_at, "completed_at": job.completed_at, "result_count": count}


@router.get("/pages/{page_id}/recognition", summary="Get page recognition results")
def get_page_recognition(page_id: UUID, db: Session = Depends(get_db)):
    if db.get(DocumentPage, page_id) is None:
        raise HTTPException(404, "Page not found")
    rows = db.scalars(select(RecognitionRecord).where(RecognitionRecord.page_id == page_id)
                      .order_by(RecognitionRecord.created_at.desc())).all()
    return rows


@router.get("/documents/{document_id}/recognition", summary="Get recognition results for a document")
def get_document_recognition(document_id: UUID, db: Session = Depends(get_db)):
    if db.get(Document, document_id) is None:
        raise HTTPException(404, "Document not found")
    return db.scalars(select(RecognitionRecord).join(DocumentPage)
                      .where(DocumentPage.document_id == document_id)
                      .order_by(DocumentPage.page_number, RecognitionRecord.created_at.desc())).all()


@router.get("/documents/{document_id}/recognition/comparison",
            summary="Get persisted OCR/HTR alternative comparisons")
def get_document_recognition_comparison(document_id: UUID, db: Session = Depends(get_db)):
    if db.get(Document, document_id) is None:
        raise HTTPException(404, "Document not found")
    rows = db.scalars(select(RecognitionRecord).join(DocumentPage)
                      .where(DocumentPage.document_id == document_id)
                      .order_by(DocumentPage.page_number, RecognitionRecord.created_at.desc())).all()
    return {
        "document_id": str(document_id),
        "pages": [
            {
                "recognition_result_id": str(row.id),
                "page_id": str(row.page_id),
                "selected_engine": row.selected_engine,
                "selected_text": row.text,
                "comparison": row.comparison,
            }
            for row in rows
        ],
    }
