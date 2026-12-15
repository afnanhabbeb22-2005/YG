"""Coordinate the existing render, preprocessing, recognition and extraction services for a batch."""
from __future__ import annotations

import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from sqlalchemy import select, update, func

from app.database.connection import redis_client
from app.database.models import (
    BulkUploadBatch,
    BulkUploadItem,
    Document,
    DocumentPage,
    ExtractionTemplate,
)
from app.database.connection import SessionLocal
from app.services.document_renderer import document_renderer
from app.services.page_service import page_service
from app.services.preprocessing.preprocessing_service import preprocessing_service
from app.services.ocr.job_service import recognition_job_service
from app.services.extraction.job_service import extraction_job_service
from app.services.resource_monitor import resource_monitor
from app.config import settings


class BulkProcessor:
    def process(self, db, batch_id):
        batch = db.get(BulkUploadBatch, batch_id)
        if not batch or batch.status not in {"queued", "processing", "running", "cancel_requested"}:
            return False
        batch.status = "processing"
        batch.completed_at = None
        db.commit()
        worker_id = batch.claimed_by or uuid.uuid4().hex
        now = datetime.now(timezone.utc)
        batch.claimed_by = worker_id
        batch.claim_expires_at = now + timedelta(minutes=20)
        db.commit()

        template = db.get(ExtractionTemplate, batch.extraction_template_id) if batch.extraction_template_id else None
        if not template or not template.is_approved or template.version != batch.extraction_template_version:
            batch.status = "failed"
            batch.error_message = "Approved extraction template snapshot is no longer available"
            batch.completed_at = datetime.now(timezone.utc)
            db.commit()
            return False

        started = time.monotonic()
        ids = db.scalars(
            select(BulkUploadItem.id).where(
                BulkUploadItem.batch_id == batch.id,
                BulkUploadItem.status == "uploaded",
            ).order_by(BulkUploadItem.manifest_index)
        ).all()
        max_workers = max(1, min(settings.BATCH_MAX_CONCURRENT_DOCUMENTS, 6))

        def process_item(item_id):
            session = SessionLocal()
            worker_token = uuid.uuid4().hex
            try:
                item = session.get(BulkUploadItem, item_id)
                batch_row = session.get(BulkUploadBatch, batch_id)
                if not item or not batch_row:
                    return False
                if item.processing_status == "completed":
                    return True
                if batch_row.status in {"cancel_requested", "cancelled"}:
                    item.processing_status = "cancelled"
                    item.processing_stage = "cancelled"
                    session.commit()
                    return False
                if item.next_retry_at and item.next_retry_at > datetime.now(timezone.utc):
                    return False

                claimed = session.execute(
                    update(BulkUploadItem)
                    .where(
                        BulkUploadItem.id == item_id,
                        BulkUploadItem.processing_status.in_(["pending", "processing", "failed"]),
                        (BulkUploadItem.claim_expires_at.is_(None) |
                         (BulkUploadItem.claim_expires_at < datetime.now(timezone.utc))),
                    )
                    .values(claimed_by=worker_token, claim_expires_at=datetime.now(timezone.utc),
                            processing_status="processing")
                )
                session.commit()
                if claimed.rowcount != 1:
                    return False

                item = session.get(BulkUploadItem, item_id)
                document = session.get(Document, item.document_id)
                if not document:
                    raise ValueError("Uploaded document is unavailable")

                resource = resource_monitor.snapshot()
                if resource["throttled"]:
                    item.next_retry_at = datetime.now(timezone.utc)
                    session.commit()
                    return False

                pages = session.scalars(select(DocumentPage).where(
                    DocumentPage.document_id == document.id
                ).order_by(DocumentPage.page_number)).all()

                if not pages:
                    item.processing_stage = "render"
                    item.stage_started_at = datetime.now(timezone.utc)
                    session.commit()
                    rendered = document_renderer.render_document(
                        document_id=document.id, storage_path=document.storage_path)
                    registered = page_service.register_pages(session, document.id, rendered)
                    document.status = "rendered"
                    document.total_pages = len(registered)
                    item.stage_completed_at = datetime.now(timezone.utc)
                    session.commit()
                else:
                    item.processing_stage = "render"
                    item.stage_completed_at = datetime.now(timezone.utc)
                    session.commit()

                item.processing_stage = "preprocess"
                item.stage_started_at = datetime.now(timezone.utc)
                session.commit()
                pages = session.scalars(select(DocumentPage).where(
                    DocumentPage.document_id == document.id
                ).order_by(DocumentPage.page_number)).all()
                for page in pages:
                    if not page.processed_image_path:
                        preprocessing_service.preprocess_page(session, page.id)
                item.stage_completed_at = datetime.now(timezone.utc)
                session.commit()

                item.processing_stage = "ocr"
                item.stage_started_at = datetime.now(timezone.utc)
                session.commit()
                batch_row = session.get(BulkUploadBatch, batch_id)
                recognition_config = dict(batch_row.recognition_config or {})
                recognition_config.setdefault("language", "fr")
                recognition_config.setdefault("text_mode", "printed")
                recognition_config.setdefault("quality", "clear")
                recognition_config.setdefault("batch_size", 1)
                recognition_job = recognition_job_service.enqueue_document(
                    session, document.id, recognition_config, batch_row.created_by_user_id)
                item.recognition_job_id = recognition_job.id
                session.commit()
                recognition_job_service.process_document(
                    session, document.id, recognition_config, recognition_job.id)
                session.refresh(recognition_job)
                if recognition_job.status != "completed":
                    raise ValueError(recognition_job.error_message or "Recognition did not complete")
                item.stage_completed_at = datetime.now(timezone.utc)
                session.commit()

                item.processing_stage = "extract"
                item.stage_started_at = datetime.now(timezone.utc)
                session.commit()
                extraction_job = extraction_job_service.enqueue(
                    session, document.id, template, template.version, batch_row.created_by_user_id)
                item.extraction_job_id = extraction_job.id
                session.commit()
                extraction_job_service.process(
                    session, document.id,
                    {"template_id": str(template.id), "template_version": template.version},
                    extraction_job.id)
                session.refresh(extraction_job)
                if extraction_job.status != "completed":
                    raise ValueError(extraction_job.error_message or "Extraction did not complete")

                item.processing_status = "completed"
                item.processing_stage = "completed"
                item.stage_completed_at = datetime.now(timezone.utc)
                item.error_message = None
                item.claimed_by = None
                item.claim_expires_at = None
                item.permanent_error = False
                session.commit()
                return True
            except Exception as exc:
                session.rollback()
                item = session.get(BulkUploadItem, item_id)
                if item:
                    item.retry_count = (item.retry_count or 0) + 1
                    item.claimed_by = None
                    item.claim_expires_at = None
                    if item.retry_count > 3:
                        item.processing_status = "failed"
                        item.permanent_error = True
                    else:
                        item.processing_status = "failed"
                        item.next_retry_at = datetime.now(timezone.utc) + timedelta(seconds=2 ** item.retry_count)
                    item.error_message = str(exc)[:4000]
                    session.commit()
                return False
            finally:
                session.close()

        completed = 0
        with ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="bulk-document") as pool:
            futures = [pool.submit(process_item, item_id) for item_id in ids]
            for future in as_completed(futures):
                try:
                    completed += int(bool(future.result()))
                except Exception:
                    pass

        batch = db.get(BulkUploadBatch, batch_id)
        total = len(ids)
        failed_count = db.scalar(select(func.count(BulkUploadItem.id)).where(
            BulkUploadItem.batch_id == batch_id,
            BulkUploadItem.processing_status == "failed",
        )) or 0
        elapsed = time.monotonic() - started
        batch.processed_count = completed
        batch.failed_processing_count = failed_count
        batch.processing_progress = int(completed * 100 / max(total, 1))
        batch.progress = 100 if failed_count == 0 and completed == total else batch.processing_progress
        batch.status = "failed" if failed_count else ("completed" if completed == total else "paused")
        batch.completed_at = datetime.now(timezone.utc) if batch.status in {"completed", "failed"} else None
        batch.metrics = {
            **resource_monitor.snapshot(),
            "elapsed_seconds": round(elapsed, 3),
            "documents_per_minute": round(completed * 60 / elapsed, 3) if elapsed else None,
            "max_concurrent_documents": max_workers,
            "retry_count": db.scalar(select(
                func.coalesce(func.sum(BulkUploadItem.retry_count), 0)
            ).where(BulkUploadItem.batch_id == batch_id)) or 0,
        }
        batch.claimed_by = None
        batch.claim_expires_at = None
        db.commit()
        return True


bulk_processor = BulkProcessor()
