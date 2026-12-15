from uuid import uuid4
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.main import app
from app.database.connection import engine, get_db
from app.database.models import (Document, ExtractionResult, ExtractionTemplate, ProcessingJob,
                                 Project, RecognitionRecord, DocumentPage, User)
from app.services.auth import authorize_request, get_current_user


def test_field_record_review_audit_and_stale_version_are_transactional():
    connection = engine.connect()
    outer = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    reviewer = User(email=f"reviewer-{uuid4()}@example.test", password_hash="fixture-only", is_active=True)
    session.add(reviewer); session.flush()
    def override_db():
        yield session
    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[authorize_request] = lambda: None
    app.dependency_overrides[get_current_user] = lambda: reviewer
    try:
        project = session.scalar(select(Project).where(Project.name == "Milestone 2B Public Benchmark Verification"))
        document = session.scalar(select(Document).where(Document.project_id == project.id,
                                                          Document.original_filename == "FRA_VAL_001_REF_001.png"))
        recognition = session.scalar(select(RecognitionRecord).where(RecognitionRecord.text == "PROVINCE",
            RecognitionRecord.page_id.in_(select(DocumentPage.id).where(DocumentPage.document_id == document.id))))
        template = ExtractionTemplate(project_id=project.id, name=f"review-test-{uuid4()}", version=1,
            output_language="original", is_approved=True,
            field_schema={"schema_version": 1, "fields": [{"field_id": "heading", "display_name": "Heading",
             "data_type": "string", "required": True, "constraints": {}},
             {"field_id": "people", "display_name": "People", "data_type": "list", "required": False,
              "constraints": {}, "items": {"field_id": "person", "display_name": "Person", "data_type": "object",
               "required": False, "constraints": {}, "fields": [{"field_id": "name", "display_name": "Name",
                "data_type": "string", "required": True, "constraints": {}}]}}]})
        job = ProcessingJob(document_id=document.id, template_id=template.id, job_type="extraction",
                            status="completed", progress=100, processing_config={})
        session.add_all([template, job]); session.flush()
        result = ExtractionResult(job_id=job.id, document_id=document.id, template_id=template.id,
            template_version=1, record_index=0, fields={"heading": {"raw_value": "PROVINCE",
            "normalized_value": "PROVINCE", "status": "supported", "issues": [], "evidence": [
                {"source_id": str(recognition.id), "recognition_result_id": str(recognition.id),
                 "document_id": str(document.id), "page_id": str(recognition.page_id), "page_number": 1,
                 "quote": "PROVINCE", "granularity": "page"}], "human_verified": False},
            "people": {"raw_value": [{"name": "Ana"}], "normalized_value": [{"name": "Ana"}],
                "status": "supported", "evidence": [{"source_id": str(recognition.id), "quote": "PROVINCE"}]},
            "people[0].name": {"raw_value": "Ana", "normalized_value": "Ana", "status": "supported",
                "issues": [], "evidence": [{"source_id": str(recognition.id), "quote": "PROVINCE"}]}} ,
            model_provider="test", model_name="fixture", review_status="machine_draft")
        session.add(result); session.commit(); result_id = result.id
        client = TestClient(app)
        approved_field = client.post(f"/api/extraction-results/{result_id}/fields/heading/review",
                                     json={"action": "approve", "expected_version": 1})
        assert approved_field.status_code == 200, approved_field.text
        corrected = client.post(f"/api/extraction-results/{result_id}/fields/heading/review",
            json={"action": "edit", "expected_version": 2, "value": "PROVINCE", "notes": "Compared to public reference",
                  "evidence": [{"source_id": str(recognition.id), "quote": "PROVINCE"}]})
        assert corrected.status_code == 200 and corrected.json()["field"]["review"]["status"] == "edited"
        stale = client.post(f"/api/extraction-results/{result_id}/fields/heading/review",
                            json={"action": "reopen", "expected_version": 1})
        assert stale.status_code == 409
        invalid_evidence = client.post(f"/api/extraction-results/{result_id}/fields/heading/review",
            json={"action": "edit", "expected_version": 3, "value": "Other",
                  "evidence": [{"source_id": str(uuid4()), "quote": "Other"}]})
        assert invalid_evidence.status_code == 422
        repeated = client.post(f"/api/extraction-results/{result_id}/fields/people[0].name/review",
                               json={"action": "approve", "expected_version": 3})
        assert repeated.status_code == 200, repeated.text
        invalid_transition = client.post(f"/api/extraction-results/{result_id}/review",
            json={"action": "approve", "expected_version": 4})
        assert invalid_transition.status_code == 409
        submitted = client.post(f"/api/extraction-results/{result_id}/review",
                                json={"action": "submit", "expected_version": 4})
        assert submitted.status_code == 200 and submitted.json()["review_status"] == "submitted"
        approved_record = client.post(f"/api/extraction-results/{result_id}/review",
                                      json={"action": "approve", "expected_version": 5})
        assert approved_record.status_code == 200, approved_record.text
        assert approved_record.json()["human_verified"] is True
        audit = client.get(f"/api/projects/{project.id}/audit-events", params={"result_id": str(result_id)})
        assert audit.status_code == 200 and audit.json()["total"] == 5
        assert all(event["reviewer_user_id"] == str(reviewer.id) and
                   event["reviewer_identity"] == reviewer.email for event in audit.json()["items"])
        listed = client.get(f"/api/projects/{project.id}/records", params={"review_status": "approved", "q": "PROVINCE"})
        assert listed.status_code == 200 and any(x["id"] == str(result_id) for x in listed.json()["items"])
        fields = client.get(f"/api/projects/{project.id}/records", params={"field_status": "supported"})
        assert fields.status_code == 200 and any(x["id"] == str(result_id) for x in fields.json()["items"])
        summary = client.get(f"/api/projects/{project.id}/workflow-summary")
        assert summary.status_code == 200 and summary.json()["records_by_review_status"]["approved"] >= 1
    finally:
        app.dependency_overrides.clear()
        session.close()
        outer.rollback()
        connection.close()
