"""Coordinate the existing render, preprocessing, recognition and extraction services for a batch."""
from __future__ import annotations

from datetime import datetime, timezone
from sqlalchemy import select

from app.database.connection import redis_client
from app.database.models import (
    BulkUploadBatch,
    BulkUploadItem,
    Document,
    DocumentPage,
    ExtractionTemplate,
)
from app.services.document_renderer import document_renderer
from app.services.page_service import page_service
from app.services.preprocessing.preprocessing_service import preprocessing_service
from app.services.ocr.job_service import recognition_job_service
from app.services.extraction.job_service import extraction_job_service


class BulkProcessor:
    def process(self, db, batch_id):
        batch = db.get(BulkUploadBatch, batch_id)
        if not batch or batch.status not in {"queued", "processing", "running", "cancel_requested"}:
            return False
        batch.status = "processing"
        batch.completed_at = None
        db.commit()

        template = db.get(ExtractionTemplate, batch.extraction_template_id) if batch.extraction_template_id else None
        if not template or not template.is_approved or template.version != batch.extraction_template_version:
            batch.status = "failed"
            batch.error_message = "Approved extraction template snapshot is no longer available"
            batch.completed_at = datetime.now(timezone.utc)
            db.commit()
            return False

        items = db.scalars(
            select(BulkUploadItem)
            .where(BulkUploadItem.batch_id == batch.id, BulkUploadItem.status == "uploaded")
            .order_by(BulkUploadItem.manifest_index)
        ).all()
        total = max(len(items), 1)
        processed = 0
        for item in items:
            db.refresh(batch)
            if batch.status == "cancel_requested":
                item.processing_status = "cancelled"
                batch.status = "cancelled"
                batch.completed_at = datetime.now(timezone.utc)
                db.commit()
                break
            if item.processing_status == "completed":
                processed += 1
                continue

            item.processing_status = "processing"
            db.commit()
            try:
                document = db.get(Document, item.document_id)
                if not document:
                    raise ValueError("Uploaded document is unavailable")

                pages = db.scalars(select(DocumentPage).where(
                    DocumentPage.document_id == document.id
                ).order_by(DocumentPage.page_number)).all()
                if not pages:
                    rendered = document_renderer.render_document(
                        document_id=document.id,
                        storage_path=document.storage_path,
                    )
                    registered = page_service.register_pages(db, document.id, rendered)
                    document.status = "rendered"
                    document.total_pages = len(registered)
                    db.commit()
                    pages = db.scalars(select(DocumentPage).where(
                        DocumentPage.document_id == document.id
                    ).order_by(DocumentPage.page_number)).all()

                for page in pages:
                    preprocessing_service.preprocess_page(db, page.id)

                recognition_config = dict(batch.recognition_config or {})
                recognition_config.setdefault("language", "fr")
                recognition_config.setdefault("text_mode", "printed")
                recognition_config.setdefault("quality", "clear")
                recognition_config.setdefault("batch_size", 1)
                recognition_job = recognition_job_service.enqueue_document(
                    db, document.id, recognition_config, batch.created_by_user_id
                )
                item.recognition_job_id = recognition_job.id
                db.commit()
                recognition_job_service.process_document(
                    db, document.id, recognition_config, recognition_job.id
                )

                db.refresh(recognition_job)
                if recognition_job.status == "cancel_requested":
                    item.processing_status = "cancelled"
                    batch.status = "cancelled"
                    batch.completed_at = datetime.now(timezone.utc)
                    db.commit()
                    break
                if recognition_job.status != "completed":
                    raise ValueError(recognition_job.error_message or "Recognition did not complete")

                extraction_job = extraction_job_service.enqueue(
                    db, document.id, template, template.version, batch.created_by_user_id
                )
                item.extraction_job_id = extraction_job.id
                db.commit()
                extraction_job = extraction_job_service.process(
                    db, document.id,
                    {"template_id": str(template.id), "template_version": template.version},
                    extraction_job.id,
                )
                if extraction_job.status != "completed":
                    raise ValueError(extraction_job.error_message or "Extraction did not complete")

                item.processing_status = "completed"
                item.error_message = None
                processed += 1
            except Exception as exc:
                item.processing_status = "failed"
                item.error_message = str(exc)[:4000]
                batch.failed_processing_count = (batch.failed_processing_count or 0) + 1

            batch.processed_count = processed
            batch.processing_progress = int(processed * 100 / total)
            batch.progress = int((batch.processing_progress + 100) / 2)
            db.commit()

        db.refresh(batch)
        if batch.status != "cancelled":
            failed = db.scalar(select(BulkUploadItem).where(
                BulkUploadItem.batch_id == batch.id,
                BulkUploadItem.processing_status == "failed",
            ).limit(1))
            batch.status = "failed" if failed else "completed"
            batch.completed_at = datetime.now(timezone.utc)
            batch.progress = 100 if batch.status == "completed" else batch.processing_progress
        db.commit()
        return True


bulk_processor = BulkProcessor()
