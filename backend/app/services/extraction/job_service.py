"""Extraction jobs share the recognition worker's PostgreSQL/Redis queue."""
import hashlib
import json
from pathlib import Path
from datetime import datetime, timezone
from uuid import UUID
from PIL import Image
from sqlalchemy import select
from app.database.connection import redis_client
from app.database.models import (Document, DocumentPage, ExtractionResult, ExtractionTemplate,
                                 ProcessingJob, RecognitionRecord)
from app.services.extraction.service import ExtractionService


class ExtractionJobService:
    QUEUE = "recognition:jobs"

    @staticmethod
    def _segments(record, page, document_id):
        """Expose page text plus only line/region spans actually present in raw OCR output."""
        try:
            image_path = Path(page.image_path)
            if not image_path.is_absolute():
                from app.services.storage import storage_service
                image_path = storage_service.get_file_path(page.image_path)
            with Image.open(image_path) as image:
                dimensions = list(image.size)
        except Exception:
            dimensions = None
        common = {"document_id": str(document_id), "page_id": str(page.id),
                  "page_number": page.page_number, "recognition_result_id": str(record.id),
                  "coordinate_space": "original_page_pixels", "image_dimensions": dimensions,
                  "engine": record.selected_engine, "model_id": record.model_id,
                  "engine_version": record.engine_version}
        segments = [{"source_id": str(record.id), **common, "text": record.text,
                     "geometry": record.geometry, "granularity": "page"}]
        def visit(value, path="root"):
            if isinstance(value, dict):
                text = value.get("text")
                geometry = value.get("geometry") or value.get("boundary") or value.get("polygon")
                native_region_id = value.get("line_id") or value.get("region_id") or value.get("id")
                source_pointer = path
                if isinstance(text, str) and text.strip() and geometry is not None:
                    granularity = "line" if (value.get("line_id") is not None or value.get("baseline") is not None
                                                 or ".lines." in path.lower()) else "region"
                    stable_region_key = str(native_region_id or source_pointer).replace(":", "_")
                    segments.append({"source_id": f"{record.id}:region:{stable_region_key}", **common,
                                     "text": text, "geometry": geometry,
                                     "granularity": granularity,
                                     "source_region_id": str(native_region_id) if native_region_id is not None else None,
                                     "source_pointer": source_pointer,
                                     "polygon": value.get("polygon") or value.get("boundary")})
                for key, child in value.items():
                    if isinstance(child, (list, dict)):
                        visit(child, f"{path}.{key}")
            elif isinstance(value, list):
                for index, child in enumerate(value):
                    visit(child, f"{path}.{index}")
        visit(record.raw_predictions)
        # Identical region text/geometry often appears at wrapper and raw levels.
        unique, seen = [], set()
        for segment in segments:
            signature = (segment["text"], json.dumps(segment.get("geometry"), sort_keys=True, default=str))
            if signature not in seen:
                seen.add(signature); unique.append(segment)
        return unique

    def enqueue(self, db, document_id: UUID, template: ExtractionTemplate, version: int | None = None,
                requested_by_user_id=None):
        document = db.get(Document, document_id)
        if not document:
            raise LookupError("Document not found")
        if template.project_id != document.project_id:
            raise ValueError("Template and document must belong to the same project")
        if not template.is_approved:
            raise ValueError("Template must be explicitly approved before extraction")
        if version is not None and version != template.version:
            raise ValueError("Requested template version is unavailable")
        config = {"template_id": str(template.id), "template_version": template.version}
        digest = hashlib.sha256(json.dumps([str(document_id), config], sort_keys=True).encode()).hexdigest()
        job = db.scalar(select(ProcessingJob).where(ProcessingJob.idempotency_key == digest))
        if job is None:
            job = ProcessingJob(document_id=document_id, template_id=template.id, job_type="extraction",
                                status="queued", progress=0, current_stage="queued", processing_config=config,
                                idempotency_key=digest, requested_by_user_id=requested_by_user_id)
            db.add(job); db.commit()
        if job.status in {"queued", "running"}:
            try: redis_client.lpush(self.QUEUE, str(job.id))
            except Exception: pass
        return job

    def process(self, db, document_id: UUID, config: dict, job_id: UUID):
        job = db.get(ProcessingJob, job_id)
        template = db.get(ExtractionTemplate, UUID(config["template_id"]))
        if not job or not template or not template.is_approved:
            raise ValueError("Approved extraction template is unavailable")
        job.current_stage = "extracting"; job.status = "running"; db.commit()
        pages = db.scalars(select(DocumentPage).where(DocumentPage.document_id == document_id)
                           .order_by(DocumentPage.page_number)).all()
        segments = []
        for page in pages:
            row = db.scalar(select(RecognitionRecord).join(ProcessingJob, RecognitionRecord.job_id == ProcessingJob.id)
                            .where(RecognitionRecord.page_id == page.id, ProcessingJob.job_type == "recognition",
                                   RecognitionRecord.status == "completed", RecognitionRecord.text != "")
                            .order_by(RecognitionRecord.created_at.desc()))
            if row:
                segments.extend(self._segments(row, page, document_id))
        if not segments:
            raise ValueError("Document has no completed recognition text")
        from app.database.models import Guideline
        guideline = db.get(Guideline, template.guideline_id) if template.guideline_id else None
        output = ExtractionService().extract(template.field_schema, segments,
                                              guideline.guideline_text if guideline else "")
        signatures = {}
        for item in output["records"]:
            values = {key: value.get("raw_value") for key, value in item["fields"].items()
                      if not value.get("parent_field_id")}
            signature = json.dumps(values, sort_keys=True, ensure_ascii=False, default=str)
            signatures.setdefault(signature, []).append(item)
        for duplicates in signatures.values():
            if len(duplicates) > 1:
                for duplicate in duplicates:
                    for value in duplicate["fields"].values():
                        value.setdefault("issues", []).append("duplicate_record_candidate")
                        value["status"] = "conflicting"
        for item in output["records"]:
            old = db.scalar(select(ExtractionResult).where(ExtractionResult.job_id == job_id,
                                                            ExtractionResult.record_index == item["record_index"]))
            validation_fields = {}
            for field_id, field in item["fields"].items():
                status = field.get("status", "missing")
                validation_fields[field_id] = {
                    "status": status,
                    "issues": field.get("issues", []),
                    "evidence_count": len(field.get("evidence", [])),
                    "human_verified": bool(field.get("human_verified", False)),
                }
            validation_results = {
                "record_index": item["record_index"],
                "field_count": len(validation_fields),
                "missing_count": sum(value["status"] == "missing" for value in validation_fields.values()),
                "unsupported_count": sum(value["status"] == "unsupported" for value in validation_fields.values()),
                "ambiguous_count": sum(value["status"] in {"ambiguous", "conflicting"} for value in validation_fields.values()),
                "fields": validation_fields,
            }
            if old is None:
                db.add(ExtractionResult(job_id=job_id, document_id=document_id, template_id=template.id,
                                        template_version=template.version, record_index=item["record_index"],
                                        fields=item["fields"], human_verified=False,
                                        validation_results=validation_results,
                                        model_provider=output["model_provider"], model_name=output["model_name"],
                                        model_error=item.get("model_error")))
            else:
                old.validation_results = validation_results
        job.progress = 100; job.status = "completed"; job.current_stage = "completed"
        job.completed_at = datetime.now(timezone.utc); db.commit()
        return job

extraction_job_service = ExtractionJobService()
