"""Project-scoped XLSX templates, asynchronous exports, and protected downloads."""
import re
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database.connection import get_db, redis_client
from app.database.models import (ClientWorkbookTemplate, Document, ExportJob, ExtractionAuditEvent,
                                 ExtractionResult, ExtractionTemplate, Project, User, BulkUploadBatch, BulkUploadItem)
from app.schemas.exports import ExportRequest, MappingConfig
from app.services.auth import get_current_user
from app.services.exports.engine import (MAX_WORKBOOK_BYTES, flatten_schema, generate_workbook,
                                         preview_headers, suggest_mapping, validate_workbook, SYSTEM_COLUMNS)
from app.services.storage import storage_service

router = APIRouter(prefix="/api", tags=["Excel exports"])
EXPORT_QUEUE = "historical-ai:exports"


def _safe_filename(value: str) -> str:
    value = Path(value.replace("\\", "/")).name
    value = re.sub(r"[<>:\"/\\|?*\x00-\x1f]", "_", value).strip(" .")[:180]
    if not value:
        value = "archive-export"
    if not value.lower().endswith(".xlsx"):
        value += ".xlsx"
    return value


def _job_json(job: ExportJob):
    return {"job_id": str(job.id), "project_id": str(job.project_id), "mode": job.mode,
            "status": job.status, "progress": job.progress, "error_message": job.error_message,
            "summary": job.summary, "filename": job.request_config.get("output_filename"),
            "has_download": bool(job.artifact_path), "created_at": job.created_at,
            "completed_at": job.completed_at}


@router.post("/projects/{project_id}/export-templates/upload", status_code=201)
async def upload_client_template(project_id: uuid.UUID, file: UploadFile = File(...),
                                 db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if not db.get(Project, project_id):
        await file.close()
        raise HTTPException(404, "Project not found")
    filename = Path((file.filename or "").replace("\\", "/")).name
    filename = re.sub(r"[\x00-\x1f\x7f]", "_", filename)[:255]
    if Path(filename).suffix.lower() != ".xlsx":
        await file.close()
        raise HTTPException(415, "Only .xlsx workbooks are supported; macro-enabled files are not accepted")
    data = await file.read(MAX_WORKBOOK_BYTES + 1)
    await file.close()
    try:
        sheets = validate_workbook(data)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    row_id = uuid.uuid4()
    relative = f"exports/client-templates/{project_id}/{row_id}.xlsx"
    path = storage_service.root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    row = ClientWorkbookTemplate(project_id=project_id, original_filename=filename[:255],
                                 storage_path=relative, worksheet_names=sheets,
                                 created_by_user_id=user.id)
    db.add(row)
    try:
        db.commit()
    except Exception:
        db.rollback()
        path.unlink(missing_ok=True)
        raise
    db.refresh(row)
    return {"id": str(row.id), "project_id": str(row.project_id), "original_filename": row.original_filename,
            "worksheet_names": row.worksheet_names, "mapping_approved": False, "created_at": row.created_at}


@router.get("/projects/{project_id}/export-templates")
def list_client_templates(project_id: uuid.UUID, db: Session = Depends(get_db)):
    rows = db.scalars(select(ClientWorkbookTemplate).where(ClientWorkbookTemplate.project_id == project_id)
                      .order_by(ClientWorkbookTemplate.created_at.desc())).all()
    return [{"id": str(row.id), "project_id": str(row.project_id), "original_filename": row.original_filename,
             "worksheet_names": row.worksheet_names, "mapping_config": row.mapping_config,
             "mapping_approved": row.mapping_approved, "created_at": row.created_at} for row in rows]


@router.get("/export-templates/{template_id}/original")
def download_client_template(template_id: uuid.UUID, db: Session = Depends(get_db)):
    row = db.get(ClientWorkbookTemplate, template_id)
    if not row:
        raise HTTPException(404, "Client workbook template not found")
    return FileResponse(storage_service.get_file_path(row.storage_path), filename=row.original_filename,
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@router.get("/export-templates/{template_id}/headers")
def get_template_headers(template_id: uuid.UUID, worksheet: str, header_row: int = Query(default=1, ge=1, le=500),
                         extraction_template_id: uuid.UUID | None = None, db: Session = Depends(get_db)):
    row = db.get(ClientWorkbookTemplate, template_id)
    if not row:
        raise HTTPException(404, "Client workbook template not found")
    path = storage_service.get_file_path(row.storage_path)
    data = path.read_bytes()
    try:
        headers = preview_headers(data, worksheet, header_row)
        suggestions = []
        if extraction_template_id:
            extraction_template = db.get(ExtractionTemplate, extraction_template_id)
            if not extraction_template or extraction_template.project_id != row.project_id or not extraction_template.is_approved:
                raise HTTPException(404, "Approved extraction template not found in this project")
            suggestions = suggest_mapping(headers, flatten_schema(extraction_template.field_schema.get("fields", [])))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"worksheet": worksheet, "header_row": header_row, "headers": headers,
            "suggestions": suggestions, "suggestions_approved": False}


@router.put("/export-templates/{template_id}/mapping")
def approve_template_mapping(template_id: uuid.UUID, payload: MappingConfig,
                             db: Session = Depends(get_db)):
    row = db.get(ClientWorkbookTemplate, template_id)
    if not row:
        raise HTTPException(404, "Client workbook template not found")
    if payload.worksheet not in row.worksheet_names:
        raise HTTPException(422, "Worksheet does not belong to this workbook")
    extraction_template = db.get(ExtractionTemplate, payload.extraction_template_id)
    if not extraction_template or extraction_template.project_id != row.project_id or not extraction_template.is_approved:
        raise HTTPException(422, "Mappings require an approved extraction template from the same project")
    if payload.start_row <= payload.header_row:
        raise HTTPException(422, "Data rows must begin after the selected header row")
    schema_columns = {column["field_path"]: column for column in
                      flatten_schema(extraction_template.field_schema.get("fields", [])) + SYSTEM_COLUMNS}
    allowed_paths = set(schema_columns)
    if any(column.field_path not in allowed_paths or column.column_index is None for column in payload.columns):
        raise HTTPException(422, "Each mapping must select a valid schema field and worksheet column")
    for column in payload.columns:
        if column.data_type != schema_columns[column.field_path]["data_type"]:
            raise HTTPException(422, f"Column type for {column.field_path} must match the approved schema")
    mapped_paths = {column.field_path for column in payload.columns}
    required_paths = {path for path, field in schema_columns.items() if field["required"]}
    if not required_paths.issubset(mapped_paths):
        raise HTTPException(422, "Map every required schema field before approving this workbook mapping")
    try:
        headers = preview_headers(storage_service.get_file_path(row.storage_path).read_bytes(),
                                  payload.worksheet, payload.header_row)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    by_index = {header["column_index"]: header["header"] for header in headers}
    columns = [column.model_dump() for column in payload.columns]
    for column in columns:
        if column["column_index"] in by_index and by_index[column["column_index"]]:
            # Keep existing client labels unless the user deliberately entered a new one.
            column["label"] = by_index[column["column_index"]]
    row.mapping_config = {**payload.model_dump(mode="json"), "columns": columns,
                          "extraction_template_version": extraction_template.version}
    row.mapping_approved = True
    db.commit()
    return {"id": str(row.id), "mapping_config": row.mapping_config,
            "mapping_approved": True, "original_filename": row.original_filename}


@router.post("/projects/{project_id}/exports", status_code=202)
def create_export(project_id: uuid.UUID, payload: ExportRequest,
                  db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if not db.get(Project, project_id):
        raise HTTPException(404, "Project not found")
    if payload.document_id:
        scoped_document = db.get(Document, payload.document_id)
        if not scoped_document or scoped_document.project_id != project_id:
            raise HTTPException(404, "Document not found in this project")
    if payload.batch_id:
        batch = db.get(BulkUploadBatch, payload.batch_id)
        if not batch or batch.project_id != project_id:
            raise HTTPException(404, "Batch not found in this project")
    template = db.get(ExtractionTemplate, payload.extraction_template_id)
    if not template or template.project_id != project_id or not template.is_approved:
        raise HTTPException(422, "An approved extraction template in this project is required")
    if payload.client_template_id:
        client = db.get(ClientWorkbookTemplate, payload.client_template_id)
        if not client or client.project_id != project_id or not client.mapping_approved:
            raise HTTPException(422, "Choose a client workbook with a user-approved mapping")
        mapping = client.mapping_config or {}
        if str(mapping.get("extraction_template_id")) != str(template.id):
            raise HTTPException(422, "The client mapping targets a different extraction template")
        config = {**mapping, "template_storage_path": client.storage_path,
                  "client_template_filename": client.original_filename,
                  "blank_values": payload.blank_values,
                  "include_issues": payload.include_issues,
                  "include_evidence": payload.include_evidence,
                  "include_summary": payload.include_summary}
        columns = mapping.get("columns", [])
    else:
        columns = [item.model_dump() for item in payload.columns] or (flatten_schema(template.field_schema.get("fields", [])) + SYSTEM_COLUMNS)
        schema_columns = {item["field_path"]: item for item in
                          flatten_schema(template.field_schema.get("fields", [])) + SYSTEM_COLUMNS}
        allowed = set(schema_columns)
        if not columns or any(column["field_path"] not in allowed for column in columns):
            raise HTTPException(422, "Export columns must map to fields in the approved extraction template")
        for column in columns:
            column["data_type"] = schema_columns[column["field_path"]]["data_type"]
            column["required"] = schema_columns[column["field_path"]]["required"]
        required_paths = {path for path, field in schema_columns.items() if field["required"]}
        if not required_paths.issubset({column["field_path"] for column in columns}):
            raise HTTPException(422, "Include every required schema field in the export columns")
        config = {"columns": columns, "blank_values": payload.blank_values,
                  "include_issues": payload.include_issues, "include_evidence": payload.include_evidence,
                  "include_summary": payload.include_summary}
    config.update({"output_filename": _safe_filename(payload.output_filename), "sort_by": payload.sort_by})
    query = (select(ExtractionResult).join(Document, Document.id == ExtractionResult.document_id)
             .where(Document.project_id == project_id, ExtractionResult.template_id == template.id))
    if payload.document_id:
        query = query.where(ExtractionResult.document_id == payload.document_id)
    if payload.batch_id:
        query = (query.join(BulkUploadItem, BulkUploadItem.document_id == ExtractionResult.document_id)
                 .where(BulkUploadItem.batch_id == payload.batch_id))
    if payload.record_ids:
        query = query.where(ExtractionResult.id.in_(payload.record_ids))
    if payload.sort_by == "newest_first":
        query = query.order_by(ExtractionResult.created_at.desc(), ExtractionResult.id)
    else:
        query = query.order_by(ExtractionResult.document_id, ExtractionResult.record_index, ExtractionResult.id)
    rows = db.scalars(query).yield_per(500)
    included = []
    excluded = Counter()
    selected_count = 0
    for result in rows:
        selected_count += 1
        if payload.mode == "verified" and not (result.human_verified and result.review_status == "approved"):
            excluded[result.review_status] += 1
            continue
        included.append({"id": str(result.id), "version": result.version,
                         "template_id": str(result.template_id), "template_version": result.template_version})
    if payload.record_ids and selected_count != len(payload.record_ids):
        raise HTTPException(404, "One or more selected records are unavailable in this project/template")
    snapshot_config = {**config, "extraction_template_id": str(template.id),
                       "extraction_template_version": template.version,
                       "template_name": template.name, "columns": columns,
                       "record_ids": [item["id"] for item in included]}
    first_data_row = int(snapshot_config.get("start_row", 2))
    if first_data_row + len(included) - 1 > 1_048_576:
        raise HTTPException(422, "Selected records exceed the worksheet row limit")
    job = ExportJob(project_id=project_id, requested_by_user_id=user.id,
                    client_template_id=payload.client_template_id, mode=payload.mode,
                    request_config=snapshot_config, record_snapshot=included, status="queued",
                    summary={"included_count": len(included), "excluded_total": sum(excluded.values()),
                             "excluded_by_review_status": dict(excluded)})
    db.add(job)
    db.flush()
    db.add(ExtractionAuditEvent(project_id=project_id, action="export_requested", template_id=template.id,
        template_version=template.version, reviewer_identity=user.email, reviewer_user_id=user.id,
        new_value={"export_job_id": str(job.id), "mode": payload.mode,
                   "included_count": len(included), "excluded_total": sum(excluded.values())},
        new_status="queued", evidence=[]))
    db.commit()
    try:
        redis_client.lpush(EXPORT_QUEUE, str(job.id))
    except Exception:
        # The export worker rescans persisted queued jobs after queue outages.
        pass
    return _job_json(job)


@router.get("/projects/{project_id}/exports")
def list_exports(project_id: uuid.UUID, page: int = Query(default=1, ge=1),
                 page_size: int = Query(default=25, ge=1, le=100), db: Session = Depends(get_db)):
    query = select(ExportJob).where(ExportJob.project_id == project_id)
    from sqlalchemy import func
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.order_by(ExportJob.created_at.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": [_job_json(row) for row in rows], "page": page, "page_size": page_size, "total": total}


@router.get("/exports/{job_id}")
def get_export(job_id: uuid.UUID, db: Session = Depends(get_db)):
    job = db.get(ExportJob, job_id)
    if not job:
        raise HTTPException(404, "Export job not found")
    return _job_json(job)


@router.post("/exports/{job_id}/retry")
def retry_export(job_id: uuid.UUID, db: Session = Depends(get_db)):
    job = db.get(ExportJob, job_id)
    if not job:
        raise HTTPException(404, "Export job not found")
    if job.status != "failed":
        raise HTTPException(409, "Only failed exports can be retried")
    job.status, job.progress, job.error_message, job.completed_at = "queued", 0, None, None
    db.commit()
    try:
        redis_client.lpush(EXPORT_QUEUE, str(job.id))
    except Exception:
        pass
    return _job_json(job)


@router.get("/exports/{job_id}/download")
def download_export(job_id: uuid.UUID, db: Session = Depends(get_db)):
    job = db.get(ExportJob, job_id)
    if not job or job.status != "completed" or not job.artifact_path:
        raise HTTPException(404, "Completed export not found")
    path = storage_service.get_file_path(job.artifact_path)
    return FileResponse(path, filename=job.request_config.get("output_filename", "export.xlsx"),
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


def next_queued_export_id(db: Session):
    return db.scalar(select(ExportJob.id).where(ExportJob.status == "queued").order_by(ExportJob.created_at).limit(1))


def process_export(db: Session, job_id: uuid.UUID):
    job = db.get(ExportJob, job_id)
    if not job or job.status not in {"queued", "running"}:
        return False
    job.status, job.progress, job.error_message = "running", 1, None
    db.commit()
    temp_path = None
    final_path = None
    try:
        config = job.request_config
        snapshots = job.record_snapshot
        ids = [uuid.UUID(item["id"]) for item in snapshots]
        snapshot_by_id = {item["id"]: item for item in snapshots}
        doc_names = {}

        def rows_stream():
            for start in range(0, len(ids), 400):
                id_batch = ids[start:start + 400]
                found = db.execute(select(ExtractionResult, Document.original_filename)
                    .join(Document, Document.id == ExtractionResult.document_id)
                    .where(ExtractionResult.id.in_(id_batch), Document.project_id == job.project_id)).all()
                by_id = {str(result.id): (result, filename) for result, filename in found}
                for record_id in id_batch:
                    key = str(record_id)
                    if key not in by_id:
                        raise ValueError("A selected record no longer belongs to this export project")
                    result, filename = by_id[key]
                    snapshot = snapshot_by_id[key]
                    if result.version != snapshot["version"] or result.template_version != snapshot["template_version"]:
                        raise ValueError("A record changed after export was queued; create a fresh export")
                    if job.mode == "verified" and not (result.human_verified and result.review_status == "approved"):
                        raise ValueError("A verified record lost approval after export was queued")
                    doc_names[key] = filename
                    row_fields = dict(result.fields)
                    row_fields["__record_id"] = key
                    row_fields["__document_id"] = str(result.document_id)
                    yield {"id": key, "document_id": str(result.document_id), "document_name": filename,
                           "record_index": result.record_index, "fields": row_fields,
                           "review_status": result.review_status, "human_verified": result.human_verified,
                           "version": result.version, "template_id": str(result.template_id),
                           "template_version": result.template_version}
                job.progress = min(95, int((start + len(id_batch)) / max(len(ids), 1) * 90) + 5)
                db.commit()

        template_path = storage_service.get_file_path(config["template_storage_path"]) if config.get("template_storage_path") else None
        requester = db.get(User, job.requested_by_user_id) if job.requested_by_user_id else None
        export_dir = storage_service.root / "exports" / str(job.project_id)
        export_dir.mkdir(parents=True, exist_ok=True)
        final_relative = f"exports/{job.project_id}/{job.id}.xlsx"
        final_path = storage_service.root / final_relative
        temp_path = final_path.with_name(f"{job.id}.tmp.xlsx")
        generate_workbook(temp_path, rows_stream(), config["columns"], job.mode, config,
            {"included_count": len(ids), "excluded_total": job.summary.get("excluded_total", 0),
             "requester": requester.email if requester else "", "template_name": config.get("template_name", ""),
             "template_version": config.get("extraction_template_version", "")}, template_path)
        temp_path.replace(final_path)
        job = db.get(ExportJob, job_id)
        job.artifact_path, job.status, job.progress = final_relative, "completed", 100
        job.completed_at = datetime.now(timezone.utc)
        db.add(ExtractionAuditEvent(project_id=job.project_id, action="export_completed",
            template_id=uuid.UUID(config["extraction_template_id"]),
            template_version=config["extraction_template_version"],
            reviewer_user_id=job.requested_by_user_id,
            new_value={"export_job_id": str(job.id), "included_count": len(snapshots),
                       "record_versions": [item["version"] for item in snapshots],
                       "client_template_id": str(job.client_template_id) if job.client_template_id else None},
            new_status="completed", evidence=[]))
        db.commit()
        return True
    except Exception as exc:
        db.rollback()
        if temp_path:
            temp_path.unlink(missing_ok=True)
        if final_path:
            final_path.unlink(missing_ok=True)
        job = db.get(ExportJob, job_id)
        if job:
            job.status, job.progress = "failed", 0
            job.error_message = str(exc)[:2000]
            job.completed_at = datetime.now(timezone.utc)
            db.commit()
        return False
