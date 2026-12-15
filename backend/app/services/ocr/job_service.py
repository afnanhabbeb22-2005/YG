"""Resumable, database-backed page recognition job runner."""
from datetime import datetime, timezone
import hashlib
import json
from uuid import UUID

from sqlalchemy import select, func

from app.database.models import Document, DocumentPage, ExtractionResult, ProcessingJob, RecognitionRecord
from app.database.connection import redis_client
from app.services.ocr.contract import RecognitionRequest
from app.services.ocr.recognition_service import recognition_service
from app.services.storage import storage_service
from app.services.ocr.comparison_service import recognition_comparison_service


class RecognitionJobService:
    QUEUE = "recognition:jobs"

    def enqueue_document(self, db, document_id: UUID, config: dict, requested_by_user_id=None):
        document = db.get(Document, document_id)
        if document is None:
            raise LookupError("Document not found")
        encoded = json.dumps(config, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        key = hashlib.sha256(f"{document_id}:{encoded}".encode("utf-8")).hexdigest()
        job = db.scalar(select(ProcessingJob).where(ProcessingJob.idempotency_key == key))
        if job is None:
            job = ProcessingJob(document_id=document_id, job_type="recognition", status="queued",
                                progress=0, current_stage="queued", processing_config=config,
                                idempotency_key=key, requested_by_user_id=requested_by_user_id)
            db.add(job)
            try:
                db.commit()
            except Exception:
                db.rollback()
                job = db.scalar(select(ProcessingJob).where(ProcessingJob.idempotency_key == key))
                if job is None:
                    raise
        if job.status in {"queued", "running"}:
            try:
                redis_client.lpush(self.QUEUE, str(job.id))
            except Exception:
                # The worker also reconciles queued PostgreSQL records, so a Redis
                # outage after commit cannot lose the persistent job.
                pass
        return job

    def enqueue_existing(self, db, job):
        if job.status == "completed":
            return job
        if job.status in {"running", "cancel_requested"}:
            return job
        job.status, job.current_stage, job.error_message = "queued", "queued", None
        job.completed_at = None
        db.commit()
        try:
            redis_client.lpush(self.QUEUE, str(job.id))
        except Exception:
            pass
        return job

    def process_document(self, db, document_id: UUID, config: dict, job_id: UUID | None = None):
        document = db.get(Document, document_id)
        if document is None:
            raise LookupError("Document not found")
        job = db.get(ProcessingJob, job_id) if job_id else None
        if job is None:
            job = ProcessingJob(document_id=document_id, job_type="recognition", status="running",
                                progress=0, current_stage="recognition", processing_config=config,
                                started_at=datetime.now(timezone.utc))
            db.add(job)
            db.flush()
        else:
            job.status, job.current_stage, job.error_message = "running", "recognition", None
            job.started_at = job.started_at or datetime.now(timezone.utc)
        db.commit()
        pages = db.scalars(select(DocumentPage).where(DocumentPage.document_id == document_id)
                           .order_by(DocumentPage.page_number)).all()
        if not pages:
            job.status, job.error_message = "failed", "Document has no rendered pages"
            job.completed_at = datetime.now(timezone.utc)
            db.commit()
            return job
        job_id = job.id
        cancelled = False
        try:
            for index, page in enumerate(pages):
                db.refresh(job)
                if job.status == "cancel_requested":
                    job.status, job.current_stage = "cancelled", "cancelled"
                    job.completed_at = datetime.now(timezone.utc)
                    db.commit()
                    cancelled = True
                    break
                existing = db.scalar(select(RecognitionRecord).where(
                    RecognitionRecord.job_id == job_id, RecognitionRecord.page_id == page.id))
                if existing and existing.status == "completed":
                    job.progress = int((index + 1) * 100 / len(pages))
                    db.commit()
                    continue
                image = storage_service.get_file_path(page.processed_image_path or page.image_path)
                segmentation_paths = config.get("segmentation_paths", {})
                segmentation_rel = segmentation_paths.get(str(page.page_number),
                                                          segmentation_paths.get(page.page_number))
                segmentation = storage_service.get_file_path(segmentation_rel) if segmentation_rel else None
                request = RecognitionRequest(image_path=image, language=config["language"],
                                             text_mode=config["text_mode"], engine=config.get("engine"),
                                             model=config.get("model"), batch_size=config.get("batch_size", 1),
                                             segmentation_path=segmentation,
                                             preprocessing_profile=config.get("preprocessing_profile"))
                result = recognition_service.recognize(request, quality=config.get("quality", "clear"))
                values = dict(language=result.language, text_mode=result.text_mode, status=result.status,
                              text=result.text, selected_engine=result.selected_engine, model_id=result.model_id,
                              engine_version=result.engine_version, confidence=result.confidence,
                              geometry=result.geometry, raw_predictions=result.to_dict()["raw_predictions"],
                              review_required=True, routing_reason=result.routing_reason,
                              comparison=recognition_comparison_service.compare(result.to_dict()["raw_predictions"]),
                              processing_seconds=result.processing_seconds)
                if existing:
                    for key, value in values.items():
                        setattr(existing, key, value)
                else:
                    db.add(RecognitionRecord(page_id=page.id, job_id=job_id, **values))
                page.raw_text, page.detected_language = result.text, result.language
                page.text_type = result.text_mode
                page.status = "recognized" if result.text else "recognition_failed"
                job.progress = int((index + 1) * 100 / len(pages))
                db.commit()
            if not cancelled:
                job.status, job.current_stage = "completed", "completed"
                document.status = "recognized"
        except Exception as exc:
            db.rollback()
            job = db.get(ProcessingJob, job_id)
            job.status, job.error_message = "failed", str(exc)[:4000]
            job.current_stage = "recognition_failed"
        job.completed_at = datetime.now(timezone.utc)
        db.commit()
        return job

    @staticmethod
    def status(db, job_id: UUID):
        job = db.get(ProcessingJob, job_id)
        if not job:
            return None
        result_model = ExtractionResult if job.job_type == "extraction" else RecognitionRecord
        count = db.scalar(select(func.count(result_model.id)).where(result_model.job_id == job_id)) or 0
        return job, count


recognition_job_service = RecognitionJobService()
