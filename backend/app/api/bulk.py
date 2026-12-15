"""Persistent, resumable project-scoped bulk document ingestion."""
from __future__ import annotations

import hashlib
import json
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from app.database.connection import get_db, redis_client
from app.database.models import (
    BulkUploadBatch,
    BulkUploadItem,
    ClientWorkbookTemplate,
    Document,
    ExtractionTemplate,
    Guideline,
    Project,
    User,
)
from app.services.auth import get_current_user
from app.services.storage import storage_service
from app.config import settings

router = APIRouter(prefix="/api", tags=["Bulk document ingestion"])
BATCH_QUEUE = "historical-ai:bulk-batches"
UPLOAD_SEMAPHORE = "historical-ai:bulk-upload-slots"


class CreateBatchRequest(BaseModel):
    expected_file_count: int = Field(default=0, ge=0, le=2000)
    expected_total_size: int = Field(default=0, ge=0)
    extraction_template_id: uuid.UUID | None = None
    extraction_template_version: int | None = None
    client_template_id: uuid.UUID | None = None
    recognition_config: dict = Field(default_factory=dict)


def _batch_json(batch: BulkUploadBatch):
    return {
        "batch_id": str(batch.id),
        "project_id": str(batch.project_id),
        "status": batch.status,
        "progress": batch.progress,
        "upload_progress": batch.upload_progress,
        "processing_progress": batch.processing_progress,
        "expected_file_count": batch.expected_file_count,
        "expected_total_size": batch.expected_total_size,
        "uploaded_count": batch.uploaded_count,
        "failed_count": batch.failed_count,
        "duplicate_count": batch.duplicate_count,
        "processed_count": batch.processed_count,
        "failed_processing_count": batch.failed_processing_count,
        "error_message": batch.error_message,
        "extraction_template_id": str(batch.extraction_template_id) if batch.extraction_template_id else None,
        "extraction_template_version": batch.extraction_template_version,
        "client_template_id": str(batch.client_template_id) if batch.client_template_id else None,
        "summary": batch.summary,
        "metrics": batch.metrics,
        "created_at": batch.created_at,
        "updated_at": batch.updated_at,
        "completed_at": batch.completed_at,
    }


def _refresh_batch_counts(db: Session, batch: BulkUploadBatch):
    batch.uploaded_count = db.scalar(select(func.count()).select_from(BulkUploadItem).where(
        BulkUploadItem.batch_id == batch.id, BulkUploadItem.status.in_(["uploaded", "duplicate"]))) or 0
    batch.failed_count = db.scalar(select(func.count()).select_from(BulkUploadItem).where(
        BulkUploadItem.batch_id == batch.id, BulkUploadItem.status == "failed")) or 0
    batch.duplicate_count = db.scalar(select(func.count()).select_from(BulkUploadItem).where(
        BulkUploadItem.batch_id == batch.id, BulkUploadItem.status == "duplicate")) or 0
    batch.processed_count = db.scalar(select(func.count()).select_from(BulkUploadItem).where(
        BulkUploadItem.batch_id == batch.id, BulkUploadItem.processing_status == "completed")) or 0
    batch.failed_processing_count = db.scalar(select(func.count()).select_from(BulkUploadItem).where(
        BulkUploadItem.batch_id == batch.id, BulkUploadItem.processing_status == "failed")) or 0
    total = batch.expected_file_count or batch.uploaded_count + batch.failed_count
    batch.upload_progress = int((batch.uploaded_count + batch.failed_count) * 100 / max(total, 1))
    batch.processing_progress = int(batch.processed_count * 100 / max(batch.uploaded_count, 1))
    batch.progress = int((batch.upload_progress + batch.processing_progress) / 2)


@router.post("/projects/{project_id}/bulk-batches", status_code=201)
def create_bulk_batch(project_id: uuid.UUID, payload: CreateBatchRequest,
                      db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    if payload.expected_file_count > settings.BULK_MAX_FILES:
        raise HTTPException(422, f"Batch exceeds the {settings.BULK_MAX_FILES}-file limit")
    if payload.expected_total_size > settings.BULK_MAX_AGGREGATE_SIZE_MB * 1024 * 1024:
        raise HTTPException(422, f"Batch exceeds the {settings.BULK_MAX_AGGREGATE_SIZE_MB} MB aggregate limit")
    template = None
    if payload.extraction_template_id:
        template = db.get(ExtractionTemplate, payload.extraction_template_id)
        if not template or template.project_id != project_id or not template.is_approved:
            raise HTTPException(422, "Choose an approved extraction template in this project")
        if payload.extraction_template_version is not None and payload.extraction_template_version != template.version:
            raise HTTPException(409, "Approved extraction template version changed")
    guideline = db.get(Guideline, template.guideline_id) if template and template.guideline_id else None
    if guideline and guideline.project_id != project_id:
        raise HTTPException(422, "Extraction guideline must belong to this project")
    workbook_snapshot = None
    if payload.client_template_id:
        client = db.get(ClientWorkbookTemplate, payload.client_template_id)
        if not client or client.project_id != project_id or not client.mapping_approved:
            raise HTTPException(422, "Choose an approved client workbook mapping")
        if template and str((client.mapping_config or {}).get("extraction_template_id")) != str(template.id):
            raise HTTPException(422, "Client workbook mapping targets a different extraction template")
        mapping_config = client.mapping_config or {}
        if template and mapping_config.get("extraction_template_version") not in (None, template.version):
            raise HTTPException(409, "Client workbook mapping targets a different extraction template version")
        mapping_json = json.dumps(mapping_config, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        workbook_snapshot = {
            "id": str(client.id),
            "original_filename": client.original_filename,
            "storage_path": client.storage_path,
            "mapping_config": mapping_config,
            "mapping_version": hashlib.sha256(mapping_json.encode("utf-8")).hexdigest(),
        }
    configuration_snapshot = {
        "extraction_template": {
            "id": str(template.id) if template else None,
            "version": template.version if template else None,
            "guideline_id": str(guideline.id) if guideline else None,
            "guideline_version": guideline.version if guideline else None,
        },
        "client_workbook": workbook_snapshot,
    }
    batch = BulkUploadBatch(
        project_id=project_id,
        created_by_user_id=user.id,
        extraction_template_id=template.id if template else None,
        extraction_template_version=template.version if template else None,
        client_template_id=payload.client_template_id,
        recognition_config=payload.recognition_config,
        expected_file_count=payload.expected_file_count,
        expected_total_size=payload.expected_total_size,
        summary={"configuration_snapshot": configuration_snapshot},
        status="uploading",
    )
    db.add(batch)
    db.commit()
    db.refresh(batch)
    return _batch_json(batch)


def _free_disk_bytes():
    return shutil.disk_usage(storage_service.root).free


def _reserve_upload_slot() -> str | None:
    token = uuid.uuid4().hex
    try:
        current = redis_client.incr("historical-ai:bulk-upload-active")
        redis_client.expire("historical-ai:bulk-upload-active", 3600)
        if current > settings.BULK_MAX_CONCURRENT_UPLOADS:
            redis_client.decr("historical-ai:bulk-upload-active")
            return None
        redis_client.set(f"{UPLOAD_SEMAPHORE}:{token}", "1", ex=3600)
        return token
    except Exception:
        return token


def _release_upload_slot(token: str | None):
    if not token:
        return
    try:
        redis_client.delete(f"{UPLOAD_SEMAPHORE}:{token}")
        redis_client.decr("historical-ai:bulk-upload-active")
    except Exception:
        pass


def _safe_filename(filename: str) -> str:
    name = Path(filename.replace("\\", "/")).name
    name = "".join(ch for ch in name if ch >= " " and ch not in "\x7f<>:\"/\\|?*")[:500]
    return name or "document"


def _validate_upload_content(path: Path, extension: str):
    from PIL import Image
    from pypdf import PdfReader
    if extension == ".pdf":
        with path.open("rb") as source:
            reader = PdfReader(source)
            if reader.is_encrypted:
                raise ValueError("Encrypted PDFs are not supported")
            if len(reader.pages) == 0:
                raise ValueError("PDF contains no pages")
            if len(reader.pages) > 500:
                raise ValueError("PDF exceeds the 500-page limit")
        return
    with Image.open(path) as image:
        if image.format not in {"JPEG", "PNG", "TIFF", "WEBP"}:
            raise ValueError("Uploaded file content is not a supported image")
        if getattr(image, "n_frames", 1) > 500:
            raise ValueError("Image exceeds the 500-frame limit")
        if image.width * image.height > 50_000_000:
            raise ValueError("Rendered image exceeds the 50 MP limit")
        image.verify()


@router.post("/bulk-batches/{batch_id}/files", status_code=201)
async def upload_batch_file(batch_id: uuid.UUID, manifest_index: int = Form(...),
                            duplicate_decision: str = Form(default="record_duplicate"),
                            file: UploadFile = File(...),
                            db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    batch = db.get(BulkUploadBatch, batch_id)
    if not batch:
        raise HTTPException(404, "Bulk upload batch not found")
    if manifest_index < 0:
        raise HTTPException(422, "Manifest index must be non-negative")
    if batch.status not in {"uploading", "failed"}:
        raise HTTPException(409, "Batch is not accepting uploads")
    if batch.expected_file_count and manifest_index >= batch.expected_file_count:
        raise HTTPException(422, "Manifest index exceeds the expected file count")
    if duplicate_decision not in {"record_duplicate", "allow_duplicate"}:
        raise HTTPException(422, "Duplicate decision must be record_duplicate or allow_duplicate")

    slot = _reserve_upload_slot()
    if slot is None:
        raise HTTPException(429, "Too many simultaneous uploads")
    temp_path = None
    existing = None
    try:
        filename = _safe_filename(file.filename or "")
        suffix = Path(filename).suffix.lower()
        if suffix not in {".pdf", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp"}:
            raise HTTPException(415, "Unsupported document format")
        if batch.expected_total_size and batch.expected_total_size > settings.BULK_MAX_AGGREGATE_SIZE_MB * 1024 * 1024:
            raise HTTPException(422, "Batch aggregate size limit exceeded")
        reserved = settings.BULK_MIN_FREE_DISK_GB * 1024 * 1024 * 1024
        if _free_disk_bytes() - reserved < 0:
            raise HTTPException(507, "Minimum free disk reserve is unavailable")

        existing = db.scalar(select(BulkUploadItem).where(
            BulkUploadItem.batch_id == batch_id,
            BulkUploadItem.manifest_index == manifest_index,
        ))
        if existing and existing.status == "uploaded":
            return {"batch_id": str(batch.id), "manifest_index": manifest_index,
                    "id": str(existing.document_id) if existing.document_id else str(existing.id),
                    "status": "uploaded", "idempotent": True,
                    "document_id": str(existing.document_id) if existing.document_id else None,
                    "checksum_sha256": existing.checksum_sha256,
                    "duplicate_decision": existing.duplicate_decision}

        item = existing or BulkUploadItem(
            batch_id=batch_id, project_id=batch.project_id, manifest_index=manifest_index,
            original_filename=filename, status="pending",
        )
        if existing is None:
            db.add(item)
            db.flush()

        document_dir = storage_service.root / "bulk-temp" / str(batch_id)
        document_dir.mkdir(parents=True, exist_ok=True)
        temp_path = document_dir / f"{item.id}.tmp"
        checksum = hashlib.sha256()
        size = 0
        max_size = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
        with temp_path.open("wb") as target:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > max_size:
                    raise HTTPException(413, f"File exceeds {settings.MAX_UPLOAD_SIZE_MB} MB")
                target.write(chunk)
                checksum.update(chunk)
        if size == 0:
            raise HTTPException(400, "Uploaded file is empty")
        existing_size = db.scalar(select(func.coalesce(func.sum(BulkUploadItem.file_size), 0)).where(
            BulkUploadItem.batch_id == batch_id,
            BulkUploadItem.status.in_(["uploaded", "duplicate"]),
        )) or 0
        aggregate_limit = settings.BULK_MAX_AGGREGATE_SIZE_MB * 1024 * 1024
        if int(existing_size) + size > aggregate_limit:
            raise HTTPException(422, f"Batch exceeds the {settings.BULK_MAX_AGGREGATE_SIZE_MB} MB aggregate limit")
        digest = checksum.hexdigest()
        _validate_upload_content(temp_path, suffix)

        duplicate = db.scalar(
            select(BulkUploadItem)
            .where(BulkUploadItem.project_id == batch.project_id,
                   BulkUploadItem.checksum_sha256 == digest,
                   BulkUploadItem.status == "uploaded")
            .order_by(BulkUploadItem.created_at)
        )
        if duplicate is None:
            checksum_document = db.scalar(select(Document).where(
                Document.project_id == batch.project_id,
                Document.checksum_sha256 == digest,
            ))
            if checksum_document is not None:
                duplicate_document_id = checksum_document.id
            else:
                duplicate_document_id = None
                for document in db.scalars(select(Document).where(
                    Document.project_id == batch.project_id,
                    Document.checksum_sha256.is_(None),
                )).all():
                    path = storage_service.get_file_path(document.storage_path)
                    if not path.is_file():
                        continue
                    hasher = hashlib.sha256()
                    with path.open("rb") as source:
                        for chunk in iter(lambda: source.read(1024 * 1024), b""):
                            hasher.update(chunk)
                    document.checksum_sha256 = hasher.hexdigest()
                    if document.checksum_sha256 == digest:
                        duplicate_document_id = document.id
                db.flush()
        else:
            duplicate_document_id = duplicate.document_id

        if duplicate_document_id and duplicate_decision == "record_duplicate":
            temp_path.unlink(missing_ok=True)
            item.checksum_sha256 = digest
            item.file_size = size
            item.status = "duplicate"
            item.duplicate_decision = "record_duplicate"
            item.duplicate_of_document_id = duplicate_document_id
            item.processing_status = "skipped_duplicate"
            item.error_message = None
            batch.duplicate_count = (batch.duplicate_count or 0) + 1
            batch.uploaded_count = db.scalar(
                select(func.count()).select_from(BulkUploadItem).where(
                    BulkUploadItem.batch_id == batch_id,
                    BulkUploadItem.status.in_(["uploaded", "duplicate"]),
                )
            ) or 0
            db.commit()
            return {"batch_id": str(batch.id), "manifest_index": manifest_index,
                    "id": str(duplicate_document_id),
                    "status": "duplicate", "duplicate_of_document_id": str(duplicate_document_id),
                    "checksum_sha256": digest}

        document_id = uuid.uuid4()
        original_dir = storage_service.root / "originals" / str(batch.project_id)
        original_dir.mkdir(parents=True, exist_ok=True)
        final_path = original_dir / f"{document_id}{suffix}"
        temp_path.replace(final_path)
        temp_path = None
        document = Document(
            id=document_id,
            project_id=batch.project_id,
            original_filename=filename,
            storage_path=f"originals/{batch.project_id}/{document_id}{suffix}",
            file_type=suffix.lstrip("."),
            file_size=size,
            checksum_sha256=digest,
            total_pages=0,
            status="uploaded",
        )
        db.add(document)
        db.flush()
        item.document_id = document.id
        item.checksum_sha256 = digest
        item.file_size = size
        item.storage_path = document.storage_path
        item.status = "uploaded"
        item.duplicate_decision = "allow_duplicate" if duplicate_document_id else None
        item.duplicate_of_document_id = duplicate_document_id if duplicate_decision == "allow_duplicate" else None
        item.processing_status = "pending"
        item.error_message = None
        db.flush()
        batch.uploaded_count = db.scalar(
            select(func.count()).select_from(BulkUploadItem).where(
                BulkUploadItem.batch_id == batch_id,
                BulkUploadItem.status.in_(["uploaded", "duplicate"]),
            )
        ) or 0
        batch.failed_count = db.scalar(
            select(func.count()).select_from(BulkUploadItem).where(
                BulkUploadItem.batch_id == batch_id, BulkUploadItem.status == "failed",
            )
        ) or 0
        batch.upload_progress = int(batch.uploaded_count * 100 / max(batch.expected_file_count or batch.uploaded_count, 1))
        db.commit()
        return {"batch_id": str(batch.id), "manifest_index": manifest_index,
                "id": str(document.id),
                "status": "uploaded", "document_id": str(document.id),
                "checksum_sha256": digest,
                "duplicate_decision": item.duplicate_decision,
                "duplicate_of_document_id": str(duplicate_document_id) if duplicate_document_id else None}
    except HTTPException as exc:
        if existing and temp_path:
            temp_path.unlink(missing_ok=True)
        batch_item = db.scalar(select(BulkUploadItem).where(
            BulkUploadItem.batch_id == batch_id,
            BulkUploadItem.manifest_index == manifest_index,
        ))
        if batch_item:
            batch_item.status = "failed"
            batch_item.error_message = str(exc.detail)
            batch.failed_count = (batch.failed_count or 0) + 1
            db.commit()
        raise
    except Exception as exc:
        if temp_path:
            temp_path.unlink(missing_ok=True)
        batch_item = db.scalar(select(BulkUploadItem).where(
            BulkUploadItem.batch_id == batch_id,
            BulkUploadItem.manifest_index == manifest_index,
        ))
        if batch_item:
            batch_item.status = "failed"
            batch_item.error_message = str(exc)[:4000]
            batch.failed_count = (batch.failed_count or 0) + 1
            db.commit()
        raise HTTPException(400, "Uploaded file could not be validated") from exc
    finally:
        await file.close()
        _release_upload_slot(slot)


@router.get("/projects/{project_id}/bulk-batches")
def list_bulk_batches(project_id: uuid.UUID, page: int = 1, page_size: int = 25,
                      db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if not db.get(Project, project_id):
        raise HTTPException(404, "Project not found")
    page = max(page, 1)
    page_size = min(max(page_size, 1), 100)
    query = select(BulkUploadBatch).where(BulkUploadBatch.project_id == project_id)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.order_by(BulkUploadBatch.created_at.desc())
                      .offset((page - 1) * page_size).limit(page_size)).all()
    for batch in rows:
        _refresh_batch_counts(db, batch)
    db.commit()
    return {"items": [_batch_json(row) for row in rows], "page": page, "page_size": page_size, "total": total}


@router.get("/bulk-batches/{batch_id}")
def get_bulk_batch(batch_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    batch = db.get(BulkUploadBatch, batch_id)
    if not batch:
        raise HTTPException(404, "Bulk upload batch not found")
    _refresh_batch_counts(db, batch)
    db.commit()
    return _batch_json(batch)


@router.get("/bulk-batches/{batch_id}/items")
def list_bulk_items(batch_id: uuid.UUID, page: int = 1, page_size: int = 100,
                    db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    batch = db.get(BulkUploadBatch, batch_id)
    if not batch:
        raise HTTPException(404, "Bulk upload batch not found")
    page = max(page, 1)
    page_size = min(max(page_size, 1), 500)
    query = select(BulkUploadItem).where(BulkUploadItem.batch_id == batch_id)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.order_by(BulkUploadItem.manifest_index)
                      .offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": [{
        "item_id": str(row.id),
        "manifest_index": row.manifest_index,
        "original_filename": row.original_filename,
        "checksum_sha256": row.checksum_sha256,
        "file_size": row.file_size,
        "document_id": str(row.document_id) if row.document_id else None,
        "status": row.status,
        "duplicate_decision": row.duplicate_decision,
        "duplicate_of_document_id": str(row.duplicate_of_document_id) if row.duplicate_of_document_id else None,
        "processing_status": row.processing_status,
        "recognition_job_id": str(row.recognition_job_id) if row.recognition_job_id else None,
        "extraction_job_id": str(row.extraction_job_id) if row.extraction_job_id else None,
        "error_message": row.error_message,
    } for row in rows], "page": page, "page_size": page_size, "total": total}


@router.post("/bulk-batches/{batch_id}/start", status_code=202)
def start_bulk_batch(batch_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    batch = db.get(BulkUploadBatch, batch_id)
    if not batch:
        raise HTTPException(404, "Bulk upload batch not found")
    if not batch.extraction_template_id:
        raise HTTPException(422, "An approved extraction template is required")
    template = db.get(ExtractionTemplate, batch.extraction_template_id)
    if not template or not template.is_approved or template.version != batch.extraction_template_version:
        raise HTTPException(409, "The approved extraction template changed; create a new batch")
    if batch.status in {"processing", "queued", "running"}:
        return _batch_json(batch)
    uploaded = db.scalar(select(func.count()).select_from(BulkUploadItem).where(
        BulkUploadItem.batch_id == batch_id, BulkUploadItem.status == "uploaded")) or 0
    if uploaded == 0:
        raise HTTPException(409, "No uploaded documents are available to process")
    batch.status = "queued"
    batch.error_message = None
    db.commit()
    try:
        redis_client.lpush(BATCH_QUEUE, str(batch.id))
    except Exception:
        pass
    return _batch_json(batch)


@router.post("/bulk-batches/{batch_id}/resume", status_code=202)
def resume_bulk_batch(batch_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    batch = db.get(BulkUploadBatch, batch_id)
    if not batch:
        raise HTTPException(404, "Bulk upload batch not found")
    if batch.status not in {"failed", "cancelled", "processing", "paused", "completed"}:
        raise HTTPException(409, "Batch cannot be resumed in this state")
    batch.status = "queued"
    batch.error_message = None
    batch.completed_at = None
    db.commit()
    try:
        redis_client.lpush(BATCH_QUEUE, str(batch.id))
    except Exception:
        pass
    return _batch_json(batch)


@router.post("/bulk-batches/{batch_id}/cancel", status_code=200)
def cancel_bulk_batch(batch_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    batch = db.get(BulkUploadBatch, batch_id)
    if not batch:
        raise HTTPException(404, "Bulk upload batch not found")
    if batch.status in {"completed", "cancelled"}:
        return _batch_json(batch)
    if batch.status in {"queued", "uploading"}:
        batch.status = "cancelled"
        batch.completed_at = datetime.now(timezone.utc)
    else:
        batch.status = "cancel_requested"
    batch.error_message = None
    db.commit()
    return _batch_json(batch)


@router.post("/bulk-batches/{batch_id}/retry", status_code=202)
def retry_bulk_batch(batch_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    batch = db.get(BulkUploadBatch, batch_id)
    if not batch:
        raise HTTPException(404, "Bulk upload batch not found")
    failed = db.scalars(select(BulkUploadItem).where(
        BulkUploadItem.batch_id == batch_id,
        BulkUploadItem.processing_status.in_(["failed", "cancelled"]),
    )).all()
    for item in failed:
        item.processing_status = "pending"
        item.error_message = None
        item.next_retry_at = None
        item.permanent_error = False
    batch.status = "queued"
    batch.error_message = None
    batch.completed_at = None
    db.commit()
    try:
        redis_client.lpush(BATCH_QUEUE, str(batch.id))
    except Exception:
        pass
    return _batch_json(batch)


@router.post("/bulk-batches/{batch_id}/items/{item_id}/retry", status_code=202)
def retry_bulk_item(batch_id: uuid.UUID, item_id: uuid.UUID,
                    db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    batch = db.get(BulkUploadBatch, batch_id)
    item = db.get(BulkUploadItem, item_id)
    if not batch or not item or item.batch_id != batch_id:
        raise HTTPException(404, "Bulk batch item not found")
    if item.status == "failed":
        item.status = "pending"
        item.error_message = None
        batch.status = "uploading"
        batch.completed_at = None
    elif item.processing_status in {"failed", "cancelled"}:
        item.processing_status = "pending"
        item.error_message = None
        item.next_retry_at = None
        item.permanent_error = False
        batch.status = "queued"
        batch.completed_at = None
        try:
            redis_client.lpush(BATCH_QUEUE, str(batch.id))
        except Exception:
            pass
    else:
        raise HTTPException(409, "Only failed uploads or processing items can be retried")
    db.commit()
    return list_bulk_items(batch_id, 1, 500, db, user)["items"][0] if False else {
        "item_id": str(item.id), "status": item.status, "processing_status": item.processing_status,
    }


@router.post("/bulk-batches/{batch_id}/items/{item_id}/cancel", status_code=200)
def cancel_bulk_item(batch_id: uuid.UUID, item_id: uuid.UUID,
                     db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    batch = db.get(BulkUploadBatch, batch_id)
    item = db.get(BulkUploadItem, item_id)
    if not batch or not item or item.batch_id != batch_id:
        raise HTTPException(404, "Bulk batch item not found")
    if item.processing_status in {"completed", "cancelled"}:
        return {
            "item_id": str(item.id),
            "processing_status": item.processing_status,
            "processing_stage": item.processing_stage,
        }
    item.processing_status = "cancelled"
    item.processing_stage = "cancelled"
    item.claimed_by = None
    item.claim_expires_at = None
    item.error_message = None
    db.commit()
    return {
        "item_id": str(item.id),
        "processing_status": item.processing_status,
        "processing_stage": item.processing_stage,
    }


@router.get("/bulk-batches/{batch_id}/monitor")
def monitor_bulk_batch(batch_id: uuid.UUID, db: Session = Depends(get_db),
                       user: User = Depends(get_current_user)):
    from app.services.resource_monitor import resource_monitor

    batch = db.get(BulkUploadBatch, batch_id)
    if not batch:
        raise HTTPException(404, "Bulk upload batch not found")
    items = db.scalars(select(BulkUploadItem).where(BulkUploadItem.batch_id == batch_id)).all()
    counts = {
        "total": max(len(items), batch.expected_file_count or 0),
        "uploaded": sum(item.status == "uploaded" for item in items),
        "upload_failed": sum(item.status == "failed" for item in items),
        "completed": sum(item.processing_status == "completed" for item in items),
        "failed": sum(item.processing_status == "failed" for item in items),
        "processing": sum(item.processing_status == "processing" for item in items),
        "queued": sum(item.processing_status in {"pending", "failed"} for item in items),
        "cancelled": sum(item.processing_status == "cancelled" for item in items),
        "duplicates": batch.duplicate_count,
        "retry_count": sum(item.retry_count or 0 for item in items),
    }
    extracted_count = 0
    review_count = 0
    if batch.extraction_template_id:
        from sqlalchemy import case, or_
        from app.database.models import ExtractionResult

        extracted_count, review_count = db.execute(
            select(
                func.count(ExtractionResult.id),
                func.coalesce(func.sum(case((
                    or_(
                        ExtractionResult.human_verified.is_(False),
                        ExtractionResult.review_status != "approved",
                    ),
                    1,
                ), else_=0)), 0),
            )
            .join(BulkUploadItem, BulkUploadItem.document_id == ExtractionResult.document_id)
            .where(
                BulkUploadItem.batch_id == batch_id,
                ExtractionResult.template_id == batch.extraction_template_id,
            )
        ).one()
    counts["extracted_records"] = int(extracted_count or 0)
    counts["records_requiring_review"] = int(review_count or 0)
    review_records = []
    if batch.extraction_template_id and review_count:
        from app.database.models import ExtractionResult

        review_records = [
            {
                "result_id": str(result_id),
                "document_id": str(document_id),
                "record_index": record_index,
                "review_status": review_status,
            }
            for result_id, document_id, record_index, review_status in db.execute(
                select(
                    ExtractionResult.id,
                    ExtractionResult.document_id,
                    ExtractionResult.record_index,
                    ExtractionResult.review_status,
                )
                .join(BulkUploadItem, BulkUploadItem.document_id == ExtractionResult.document_id)
                .where(
                    BulkUploadItem.batch_id == batch_id,
                    ExtractionResult.template_id == batch.extraction_template_id,
                    or_(
                        ExtractionResult.human_verified.is_(False),
                        ExtractionResult.review_status != "approved",
                    ),
                )
                .order_by(ExtractionResult.document_id, ExtractionResult.record_index, ExtractionResult.id)
                .limit(20)
            ).all()
        ]
    stage_counts = {}
    for item in items:
        stage_counts[item.processing_stage] = stage_counts.get(item.processing_stage, 0) + 1
    elapsed = batch.metrics.get("elapsed_seconds")
    dpm = batch.metrics.get("documents_per_minute")
    remaining = None
    if dpm and dpm > 0:
        remaining = round((counts["total"] - counts["completed"] - counts["cancelled"]) / dpm * 60, 1)
    try:
        queue_depth = redis_client.llen(BATCH_QUEUE)
    except Exception:
        queue_depth = None
    try:
        worker_available = bool(redis_client.exists("recognition:worker:leader"))
    except Exception:
        worker_available = None
    return {
        "batch": _batch_json(batch),
        "counts": counts,
        "review_records": review_records,
        "stage_counts": stage_counts,
        "worker": {
            "claimed": bool(batch.claimed_by),
            "claim_expires_at": batch.claim_expires_at,
            "queue_depth": queue_depth,
            "worker_available": worker_available,
        },
        "performance": {
            "elapsed_seconds": elapsed,
            "documents_per_minute": dpm,
            "estimated_remaining_seconds": remaining,
        },
        "resources": resource_monitor.snapshot(),
        "recent_errors": [
            {"item_id": str(item.id), "manifest_index": item.manifest_index,
             "error": item.error_message, "stage": item.processing_stage,
             "retry_count": item.retry_count}
            for item in items if item.error_message
        ][:50],
    }
