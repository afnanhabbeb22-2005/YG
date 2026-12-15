"""Evidence review, append-only audit, and project workspace endpoints."""
from datetime import datetime, timezone
import re
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import cast, func, select, Text
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError
from app.database.connection import get_db
from app.database.models import (Document, DocumentPage, ExtractionAuditEvent, ExtractionResult, User,
                                 ExtractionTemplate, Guideline, ProcessingJob, Project, RecognitionRecord)
from app.schemas.extraction import FieldReviewRequest, RecordReviewRequest
from app.services.extraction.job_service import ExtractionJobService
from app.services.extraction.service import _validate_value
from app.services.auth import get_current_user

router = APIRouter(prefix="/api", tags=["Extraction review and records"])

def _template_schema(db, result):
    template = db.get(ExtractionTemplate, result.template_id)
    if not template: raise HTTPException(409, "Result template is unavailable")
    return template, template.field_schema

def _find_field(fields, field_id):
    for field in fields:
        if field["field_id"] == field_id: return field
        child = _find_field(field.get("fields", []), field_id)
        if child: return child
        if field.get("items"):
            child = _find_field([field["items"]], field_id)
            if child: return child
    return None

def _resolve_field(fields, locator):
    """Resolve a schema field or a stable repeated-item locator: people[0].name."""
    match = re.fullmatch(r"([A-Za-z][A-Za-z0-9_.-]{0,99})\[(\d+)\]\.([A-Za-z][A-Za-z0-9_.-]{0,99})", locator)
    if match:
        parent = next((f for f in fields if f["field_id"] == match.group(1)), None)
        item = (parent or {}).get("items") or {}
        return _find_field(item.get("fields", []), match.group(3)) if item.get("data_type") == "object" else None
    return _find_field(fields, locator)

def _audit(db, result, project_id, action, previous_value=None, new_value=None,
           previous_status=None, new_status=None, field_id=None, notes=None, evidence=None,
           guideline_id=None, reviewer=None):
    db.add(ExtractionAuditEvent(project_id=project_id, document_id=result.document_id if result else None,
        result_id=result.id if result else None, job_id=result.job_id if result else None,
        guideline_id=guideline_id,
        template_id=result.template_id if result else None,
        template_version=result.template_version if result else None, field_id=field_id, action=action,
        previous_value=previous_value, new_value=new_value, previous_status=previous_status,
        new_status=new_status, reviewer_identity=reviewer.email if reviewer else None,
        reviewer_user_id=reviewer.id if reviewer else None, notes=notes, evidence=evidence or []))

def _verified_evidence(db, result, refs):
    if not refs: raise HTTPException(422, "Evidence references are required for a corrected value")
    verified = []
    for ref in refs:
        source_id, quote = ref.get("source_id", ""), ref.get("quote", "")
        try: recognition_id = UUID(source_id.split(":region:", 1)[0])
        except ValueError: raise HTTPException(422, "Malformed source reference")
        recognition = db.get(RecognitionRecord, recognition_id)
        if not recognition: raise HTTPException(422, "Recognition evidence source does not exist")
        page = db.get(DocumentPage, recognition.page_id)
        document = db.get(Document, result.document_id)
        if not page or page.document_id != result.document_id or not document or recognition.text is None:
            raise HTTPException(422, "Evidence source belongs to a different document")
        available = ExtractionJobService._segments(recognition, page, result.document_id)
        selected = next((segment for segment in available if segment["source_id"] == source_id), None)
        if selected is None or not quote or quote not in selected["text"]:
            raise HTTPException(422, "Evidence quote is not present in the selected recognition span")
        verified.append({"source_id": source_id, "recognition_result_id": str(recognition.id),
                         "document_id": str(document.id), "page_id": str(page.id),
                         "page_number": page.page_number, "quote": quote,
                         "geometry": selected.get("geometry"), "granularity": selected.get("granularity"),
                         "source_region_id": selected.get("source_region_id"),
                         "source_pointer": selected.get("source_pointer"),
                         "coordinate_space": selected.get("coordinate_space"),
                         "image_dimensions": selected.get("image_dimensions"),
                         "engine": recognition.selected_engine, "model_id": recognition.model_id,
                         "engine_version": recognition.engine_version})
    return verified

@router.post("/extraction-results/{result_id}/fields/{field_id}/review")
def review_field(result_id: UUID, field_id: str, payload: FieldReviewRequest, db: Session = Depends(get_db),
                 reviewer: User = Depends(get_current_user)):
    result = db.get(ExtractionResult, result_id)
    if not result: raise HTTPException(404, "Extraction result not found")
    if payload.expected_version != result.version:
        raise HTTPException(409, {"message": "Stale result version", "current_version": result.version})
    template, schema = _template_schema(db, result)
    definition = _resolve_field(schema.get("fields", []), field_id)
    if not definition: raise HTTPException(404, "Field not found in result template")
    if field_id not in result.fields: raise HTTPException(404, "Field instance not found in result")
    fields = dict(result.fields); item = dict(fields[field_id]); previous = dict(item.get("review", {}))
    old_status = previous.get("status", item.get("status", "missing"))
    action = payload.action
    verified_evidence = []
    if action == "approve":
        nested_ready = definition.get("data_type") == "object" and all(
            fields.get(child["field_id"], {}).get("review", {}).get("status") in {"approved", "edited"}
            or (fields.get(child["field_id"], {}).get("review", {}).get("status") == "missing"
                and child.get("constraints", {}).get("allow_missing_approval", False))
            for child in definition.get("fields", []))
        if item.get("status") not in {"supported", "normalized_match"} and not nested_ready:
            raise HTTPException(409, "Resolve missing, ambiguous, unsupported or conflicting value before approval")
        _, value_status, value_issues = _validate_value(definition, item.get("raw_value"), item.get("normalized_value"))
        if value_status != "supported" and not nested_ready:
            raise HTTPException(409, {"message": "Field value does not pass template validation", "issues": value_issues})
        reviewed = item.get("raw_value")
        new_status = "approved"
    elif action == "edit":
        verified_evidence = _verified_evidence(db, result, payload.evidence)
        checked, state, problems = _validate_value(definition, payload.value, payload.value)
        if state != "supported": raise HTTPException(422, {"message": "Corrected value fails template validation", "issues": problems})
        reviewed, new_status = payload.value, "edited"
    elif action == "select_candidate":
        candidates = item.get("candidates", [])
        if payload.candidate_index is None or not 0 <= payload.candidate_index < len(candidates):
            raise HTTPException(422, "candidate_index is not available")
        selected = candidates[payload.candidate_index]
        _, candidate_status, candidate_issues = _validate_value(definition, selected.get("raw_value"),
                                                                  selected.get("normalized_value"))
        if candidate_status != "supported":
            raise HTTPException(422, {"message": "Candidate fails template validation", "issues": candidate_issues})
        if payload.evidence:
            verified_evidence = _verified_evidence(db, result, payload.evidence)
        else:
            verified_evidence = _verified_evidence(db, result, selected.get("evidence", []))
        reviewed, new_status = selected.get("raw_value"), "edited"
    elif action in {"missing", "illegible", "ambiguous", "reject", "reopen"}:
        reviewed = None if action in {"missing", "illegible", "reject", "reopen"} else item.get("raw_value")
        new_status = {"missing": "missing", "illegible": "illegible", "ambiguous": "ambiguous",
                      "reject": "rejected", "reopen": "pending"}[action]
    else:
        raise HTTPException(422, "Unsupported field review action")
    item["review"] = {"status": new_status, "value": reviewed, "notes": payload.notes,
                      "evidence": verified_evidence or item.get("evidence", []),
                      "candidate_index": payload.candidate_index if action == "select_candidate" else None,
                      "reviewed_at": datetime.now(timezone.utc).isoformat()}
    fields[field_id] = item
    result.fields = fields
    if result.review_status in {"submitted", "approved", "rejected"}:
        result.review_status, result.human_verified = "in_review", False
    result.version += 1
    _audit(db, result, template.project_id, f"field_{action}", previous_value=previous or item,
           new_value=item["review"], previous_status=old_status, new_status=new_status,
           field_id=field_id, notes=payload.notes, evidence=item["review"]["evidence"],
           guideline_id=template.guideline_id, reviewer=reviewer)
    try: db.commit()
    except StaleDataError:
        db.rollback(); raise HTTPException(409, "Concurrent review changed this result; reload and retry")
    db.refresh(result)
    return {"result_id": str(result.id), "field_id": field_id, "field": result.fields[field_id],
            "review_status": result.review_status, "version": result.version}

@router.post("/extraction-results/{result_id}/review")
def review_record(result_id: UUID, payload: RecordReviewRequest, db: Session = Depends(get_db),
                  reviewer: User = Depends(get_current_user)):
    result = db.get(ExtractionResult, result_id)
    if not result: raise HTTPException(404, "Extraction result not found")
    if payload.expected_version != result.version:
        raise HTTPException(409, {"message": "Stale result version", "current_version": result.version})
    template, schema = _template_schema(db, result)
    old = result.review_status
    if payload.action == "approve":
        if old != "submitted":
            raise HTTPException(409, "Record must be submitted before approval")
        unresolved = []
        definitions = []
        def walk(items):
            for current in items:
                definitions.append(current)
                walk(current.get("fields", []))
        walk(schema.get("fields", []))
        for definition in definitions:
            if definition.get("data_type") == "list" and (definition.get("items") or {}).get("data_type") == "object":
                prefix = definition["field_id"] + "["
                concrete = [key for key in result.fields if key.startswith(prefix)]
                if concrete:
                    for key in concrete:
                        entry = result.fields[key]; status = entry.get("review", {}).get("status")
                        child_id = key.rsplit(".", 1)[-1]
                        child_definition = _find_field(definition.get("items", {}).get("fields", []), child_id)
                        allowed = bool(child_definition and child_definition.get("constraints", {}).get("allow_missing_approval", False))
                        if status not in {"approved", "edited"} and not (status == "missing" and allowed and payload.acknowledge_missing):
                            unresolved.append(key)
                    continue
            field_value = result.fields.get(definition["field_id"], {})
            review = field_value.get("review", {})
            status = review.get("status")
            allowed_missing = definition.get("constraints", {}).get("allow_missing_approval", False)
            if status in {"approved", "edited"}: continue
            if status == "missing" and allowed_missing and payload.acknowledge_missing: continue
            unresolved.append(definition["field_id"])
        if unresolved:
            raise HTTPException(409, {"message": "Record has unresolved fields", "fields": unresolved})
        result.review_status, result.human_verified = "approved", True
    elif payload.action == "submit":
        if old not in {"machine_draft", "in_review"}:
            raise HTTPException(409, f"Cannot submit a record in {old} state; reopen it first")
        result.review_status = "submitted"
    elif payload.action == "reject":
        if old not in {"submitted", "in_review"}:
            raise HTTPException(409, f"Cannot reject a record in {old} state")
        result.review_status, result.human_verified = "rejected", False
    else:
        if old not in {"approved", "rejected", "submitted"}:
            raise HTTPException(409, f"Cannot reopen a record in {old} state")
        result.review_status, result.human_verified = "in_review", False
    result.version += 1
    _audit(db, result, template.project_id, f"record_{payload.action}",
           previous_value={"review_status": old}, new_value={"review_status": result.review_status},
           previous_status=old, new_status=result.review_status, notes=payload.notes,
           guideline_id=template.guideline_id, reviewer=reviewer)
    try: db.commit()
    except StaleDataError:
        db.rollback(); raise HTTPException(409, "Concurrent review changed this result; reload and retry")
    db.refresh(result)
    return {"result_id": str(result.id), "review_status": result.review_status,
            "human_verified": result.human_verified, "version": result.version}

@router.get("/projects/{project_id}/records")
def list_records(project_id: UUID, document_id: UUID | None = None, template_id: UUID | None = None,
                 review_status: str | None = None, field_status: str | None = None,
                 language: str | None = None, q: str | None = None,
                 page: int = 1, page_size: int = 25, db: Session = Depends(get_db)):
    if not db.get(Project, project_id): raise HTTPException(404, "Project not found")
    if page < 1 or not 1 <= page_size <= 100: raise HTTPException(422, "Invalid pagination")
    stmt = select(ExtractionResult).join(Document, Document.id == ExtractionResult.document_id).where(Document.project_id == project_id)
    if document_id: stmt = stmt.where(ExtractionResult.document_id == document_id)
    if template_id: stmt = stmt.where(ExtractionResult.template_id == template_id)
    if review_status: stmt = stmt.where(ExtractionResult.review_status == review_status)
    if field_status:
        if field_status not in {"supported", "missing", "ambiguous", "conflicting", "unsupported"}:
            raise HTTPException(422, "Invalid field_status filter")
        stmt = stmt.where(cast(ExtractionResult.fields, Text).ilike(f'%"status": "{field_status}"%'))
    if language: stmt = stmt.where(Document.detected_language == language)
    if q: stmt = stmt.where(cast(ExtractionResult.fields, Text).ilike(f"%{q[:100]}%"))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(ExtractionResult.created_at.desc()).offset((page-1)*page_size).limit(page_size)).all()
    return {"items": rows, "page": page, "page_size": page_size, "total": total}

@router.get("/projects/{project_id}/workspace/documents")
def list_project_documents(project_id: UUID, page: int = 1, page_size: int = 25, db: Session = Depends(get_db)):
    if not db.get(Project, project_id): raise HTTPException(404, "Project not found")
    if page < 1 or not 1 <= page_size <= 100: raise HTTPException(422, "Invalid pagination")
    query = select(Document).where(Document.project_id == project_id)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    return {"items": db.scalars(query.order_by(Document.created_at.desc()).offset((page-1)*page_size).limit(page_size)).all(),
            "page": page, "page_size": page_size, "total": total}

@router.get("/projects/{project_id}/workflow-summary")
def workflow_summary(project_id: UUID, db: Session = Depends(get_db)):
    if not db.get(Project, project_id): raise HTTPException(404, "Project not found")
    statuses = db.execute(select(ExtractionResult.review_status, func.count()).join(Document)
                          .where(Document.project_id == project_id).group_by(ExtractionResult.review_status)).all()
    failed = db.scalar(select(func.count()).select_from(ProcessingJob).join(Document)
                       .where(Document.project_id == project_id, ProcessingJob.status == "failed")) or 0
    jobs = db.execute(select(ProcessingJob.job_type, ProcessingJob.status, func.count()).join(Document)
                      .where(Document.project_id == project_id).group_by(ProcessingJob.job_type, ProcessingJob.status)).all()
    documents = db.scalar(select(func.count()).select_from(Document).where(Document.project_id == project_id)) or 0
    return {"project_id": str(project_id), "document_count": documents,
            "records_by_review_status": dict(statuses),
            "jobs_by_type_and_status": {f"{kind}:{status}": count for kind, status, count in jobs},
            "failed_jobs": failed}

@router.get("/projects/{project_id}/audit-events")
def list_audit_events(project_id: UUID, result_id: UUID | None = None, page: int = 1,
                      page_size: int = 50, db: Session = Depends(get_db)):
    if not db.get(Project, project_id): raise HTTPException(404, "Project not found")
    if page < 1 or not 1 <= page_size <= 100: raise HTTPException(422, "Invalid pagination")
    query = select(ExtractionAuditEvent).where(ExtractionAuditEvent.project_id == project_id)
    if result_id: query = query.where(ExtractionAuditEvent.result_id == result_id)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.order_by(ExtractionAuditEvent.created_at.desc()).offset((page-1)*page_size).limit(page_size)).all()
    return {"items": rows, "page": page, "page_size": page_size, "total": total}
