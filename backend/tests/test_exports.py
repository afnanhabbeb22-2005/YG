import io
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api import exports as export_api
from app.database.connection import engine, get_db, SessionLocal
from app.database.models import (
    BulkUploadBatch, BulkUploadItem, ClientWorkbookTemplate, Document, ExportJob,
    ExtractionResult, ExtractionTemplate, ProcessingJob, Project, ProjectMembership, User,
)
from app.main import app
from app import worker
from app.services.auth import hash_password
from app.services.exports.engine import (flatten_schema, generate_workbook, preview_headers,
    suggest_mapping, validate_formula_destinations, validate_workbook)


def sample_schema():
    return [
        {"field_id": "identifier", "display_name": "Identifier", "data_type": "string", "required": True},
        {"field_id": "birth_date", "display_name": "Historical date", "data_type": "date", "required": False},
        {"field_id": "amount", "display_name": "Amount", "data_type": "integer", "required": False},
        {"field_id": "household", "display_name": "Household", "data_type": "object", "required": False,
         "fields": [{"field_id": "name", "display_name": "Name", "data_type": "string", "required": False}]},
        {"field_id": "people", "display_name": "People", "data_type": "list", "required": False,
         "items": {"data_type": "object", "fields": [
             {"field_id": "name", "display_name": "Person name", "data_type": "string", "required": False}]}},
    ]


def test_dynamic_xlsx_preserves_unicode_identifiers_dates_types_and_formula_text(tmp_path):
    columns = flatten_schema(sample_schema())
    assert [column["field_path"] for column in columns] == [
        "identifier", "birth_date", "amount", "household.name", "people[].name"]
    record = {"id": "r1", "document_id": "d1", "review_status": "machine_draft", "fields": {
        "identifier": {"raw_value": "001274", "normalized_value": "001274", "status": "supported"},
        "birth_date": {"raw_value": "10/11/1890 (old style)", "normalized_value": "1890-11-10", "status": "supported"},
        "amount": {"raw_value": -12, "normalized_value": -12, "status": "supported"},
        "name": {"raw_value": "Élodie O’Connor", "normalized_value": "Élodie O’Connor", "status": "supported"},
        "formula": {"raw_value": "=HYPERLINK(\"https://example.invalid\")", "status": "supported"},
        "people[0].name": {"raw_value": "María", "normalized_value": "María", "status": "supported"},
        "people[1].name": {"raw_value": "João", "normalized_value": "João", "status": "supported"},
        "empty": {"raw_value": None, "normalized_value": None, "status": "missing"},
    }}
    selected = [columns[0], columns[1], columns[2], columns[3], columns[4],
                {"field_path": "formula", "label": "Untrusted", "data_type": "string"},
                {"field_path": "empty", "label": "Empty", "data_type": "string"}]
    output = tmp_path / "dynamic.xlsx"
    generate_workbook(output, iter([record]), selected, "draft", {"include_issues": True, "include_evidence": True},
                      {"included_count": 1, "excluded_total": 2})
    workbook = load_workbook(output, data_only=False)
    sheet = workbook["Records"]
    assert sheet.max_row == 2
    assert sheet["A2"].value == "001274" and sheet["A2"].data_type == "s"
    assert sheet["B2"].value == "10/11/1890 (old style)" and sheet["B2"].data_type == "s"
    assert sheet["C2"].value == -12 and sheet["C2"].data_type == "n"
    assert sheet["D2"].value == "Élodie O’Connor"
    assert sheet["E2"].value == "María | João"
    assert sheet["F2"].value == '=HYPERLINK("https://example.invalid")' and sheet["F2"].data_type == "s"
    assert sheet["G2"].value is None
    assert workbook.sheetnames == ["Records", "Review issues", "Evidence"]
    workbook.close()


def test_client_workbook_mapping_preserves_other_sheets_and_formatting(tmp_path):
    source = Workbook()
    page = source.active
    page.title = "Client Data"
    page["A1"] = "Record No."
    page["B1"] = "Name"
    page["A3"].number_format = "000000"
    page["C3"] = '=A3&" "&B3'
    page.column_dimensions["A"].width = 24
    page.merge_cells("D1:E1")
    page["D1"] = "Client title"
    notes = source.create_sheet("Keep Me")
    notes["A1"] = "Client formulas and notes remain untouched"
    notes["B1"] = "=1+1"
    data = io.BytesIO()
    source.save(data)
    source.close()
    original = data.getvalue()
    assert validate_workbook(original) == ["Client Data", "Keep Me"]
    headers = preview_headers(original, "Client Data", 1)
    assert headers[0]["header"] == "Record No." and headers[1]["column_letter"] == "B"
    suggestions = suggest_mapping(headers, flatten_schema(sample_schema()))
    assert suggestions[0]["suggestion"] is None
    assert suggestions[1]["suggestion"] == "household.name" or suggestions[1]["suggestion"] is None
    assert all(item["suggestion_approved"] is False for item in suggestions)

    record = {"id": "r1", "document_id": "d1", "review_status": "approved", "fields": {
        "identifier": {"raw_value": "0005", "normalized_value": "0005", "status": "approved"},
        "name": {"raw_value": "Anaïs", "normalized_value": "Anaïs", "status": "approved"},
    }}
    template_path, output_path = tmp_path / "original.xlsx", tmp_path / "filled.xlsx"
    template_path.write_bytes(original)
    columns = [
        {"field_path": "identifier", "label": "Record No.", "data_type": "string", "column_index": 1},
        {"field_path": "household.name", "label": "Name", "data_type": "string", "column_index": 2},
    ]
    generate_workbook(output_path, iter([record]), columns, "verified",
        {"worksheet": "Client Data", "start_row": 3}, {"included_count": 1}, template_path)
    result = load_workbook(output_path, data_only=False)
    assert result.sheetnames == ["Client Data", "Keep Me"]
    assert result["Client Data"]["A3"].value == "0005"
    assert result["Client Data"]["B3"].value == "Anaïs"
    assert result["Client Data"]["A3"].number_format == "000000"
    assert result["Client Data"].column_dimensions["A"].width == 24
    assert "D1:E1" in {str(item) for item in result["Client Data"].merged_cells.ranges}
    assert result["Client Data"]["C3"].value == '=A3&" "&B3'
    assert result["Keep Me"]["A1"].value == "Client formulas and notes remain untouched"
    assert result["Keep Me"]["B1"].value == "=1+1"
    result.close()


def test_mapping_suggestions_use_descriptions_and_aliases_without_resolving_conflicts():
    columns = flatten_schema([
        {"field_id": "birth_date", "display_name": "Date of birth",
         "description": "Historical event date for the person", "aliases": ["Birth date"],
         "data_type": "date", "required": True},
        {"field_id": "death_date", "display_name": "Date of death",
         "description": "Historical event date for the person", "aliases": ["Event date"],
         "data_type": "date", "required": False},
    ])
    headers = [
        {"column_index": 1, "header": "Birth date"},
        {"column_index": 2, "header": "Historical event"},
    ]
    suggestions = suggest_mapping(headers, columns)
    assert suggestions[0]["suggestion"] == "birth_date"
    assert suggestions[1]["suggestion"] is None
    assert all(item["suggestion_approved"] is False for item in suggestions)


def test_formula_templates_are_preserved_but_mapped_formula_destinations_are_rejected(tmp_path):
    workbook = Workbook()
    workbook.active.title = "Client Data"
    workbook.active["A1"] = "Identifier"
    workbook.active["A2"] = "=1+1"
    data = io.BytesIO()
    workbook.save(data)
    workbook.close()
    assert validate_workbook(data.getvalue()) == ["Client Data"]
    path = tmp_path / "formula-template.xlsx"
    path.write_bytes(data.getvalue())
    with pytest.raises(ValueError, match="existing formula"):
        validate_formula_destinations(path, "Client Data", 2, [1])


def test_verified_export_blanks_unreviewed_optional_values(tmp_path):
    record = {"id": "r1", "document_id": "d1", "review_status": "approved", "fields": {
        "approved_field": {"raw_value": "Reviewed value", "review": {"status": "approved", "value": "Corrected value"}},
        "optional_field": {"raw_value": "Unreviewed suggestion", "normalized_value": "Suggestion", "status": "supported"},
    }}
    columns = [
        {"field_path": "approved_field", "label": "Approved", "data_type": "string"},
        {"field_path": "optional_field", "label": "Optional", "data_type": "string"},
    ]
    output = tmp_path / "verified.xlsx"
    generate_workbook(output, [record], columns, "verified", {}, {"included_count": 1})
    workbook = load_workbook(output, data_only=False)
    assert workbook["Records"]["A2"].value == "Corrected value"
    assert workbook["Records"]["B2"].value is None
    workbook.close()


def test_authenticated_export_template_to_protected_download(monkeypatch, tmp_path):
    connection = engine.connect()
    outer = connection.begin()
    db = Session(bind=connection, join_transaction_mode="create_savepoint")
    monkeypatch.setattr(export_api.storage_service, "root", tmp_path)
    monkeypatch.setattr(worker, "SessionLocal", lambda: Session(bind=connection, join_transaction_mode="create_savepoint"))
    def override_db():
        yield db
    app.dependency_overrides[get_db] = override_db
    client = TestClient(app)
    export_id = None
    batch_export_id = None
    try:
        manager = User(email=f"export-manager-{uuid4()}@example.test",
                       password_hash=hash_password("export manager test passphrase"),
                       global_role="user", is_active=True)
        viewer = User(email=f"export-viewer-{uuid4()}@example.test",
                      password_hash=hash_password("export viewer test passphrase"),
                      global_role="user", is_active=True)
        project = Project(name=f"export-project-{uuid4()}", languages=["fr"])
        db.add_all([manager, viewer, project])
        db.flush()
        db.add_all([ProjectMembership(project_id=project.id, user_id=manager.id, role="project_manager"),
                    ProjectMembership(project_id=project.id, user_id=viewer.id, role="viewer")])
        document = Document(project_id=project.id, original_filename="public fixture.pdf",
            storage_path="not-read-during-export.pdf", file_type="pdf", file_size=100, total_pages=1, status="recognized")
        db.add(document)
        db.flush()
        schema = {"schema_version": 1, "instructions": "", "fields": [
            {"field_id": "identifier", "display_name": "Identifier", "data_type": "string", "required": True, "constraints": {}},
            {"field_id": "person_name", "display_name": "Person name", "data_type": "string", "required": True, "constraints": {}},
        ]}
        extraction_template = ExtractionTemplate(project_id=project.id, name="Approved fields", field_schema=schema,
            version=1, output_language="original", is_approved=True)
        db.add(extraction_template)
        db.flush()
        extraction_job = ProcessingJob(document_id=document.id, template_id=extraction_template.id,
            job_type="extraction", status="completed", progress=100, processing_config={})
        db.add(extraction_job)
        db.flush()
        approved = ExtractionResult(job_id=extraction_job.id, document_id=document.id,
            template_id=extraction_template.id, template_version=1, record_index=0,
            fields={"identifier": {"raw_value": "000731", "normalized_value": "000731", "status": "supported",
                                    "review": {"status": "approved", "value": "000731"}},
                    "person_name": {"raw_value": "\u00c9lodie", "normalized_value": "\u00c9lodie", "status": "supported",
                                    "review": {"status": "approved", "value": "\u00c9lodie"}}},
            human_verified=True, review_status="approved")
        unresolved = ExtractionResult(job_id=extraction_job.id, document_id=document.id,
            template_id=extraction_template.id, template_version=1, record_index=1,
            fields={"identifier": {"raw_value": None, "normalized_value": None, "status": "missing"}},
            human_verified=False, review_status="machine_draft")
        db.add_all([approved, unresolved])
        db.commit()

        login = client.post("/api/auth/login", json={"email": manager.email, "password": "export manager test passphrase"})
        assert login.status_code == 200
        csrf = login.json()["csrf_token"]
        headers = {"X-CSRF-Token": csrf}
        client_book = Workbook()
        client_book.active.title = "Client Data"
        client_book.active["A1"] = "Record No."
        client_book.active["B1"] = "Name"
        client_book.active["C2"] = '=A2&" "&B2'
        unrelated = client_book.create_sheet("Unrelated")
        unrelated["A1"] = "Preserved sheet"
        unrelated["B1"] = "=1+1"
        workbook_bytes = io.BytesIO()
        client_book.save(workbook_bytes)
        client_book.close()
        uploaded = client.post(f"/api/projects/{project.id}/export-templates/upload", headers=headers,
            files={"file": ("client.xlsx", workbook_bytes.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
        assert uploaded.status_code == 201, uploaded.text
        workbook_id = uploaded.json()["id"]
        headers_response = client.get(f"/api/export-templates/{workbook_id}/headers",
            params={"worksheet": "Client Data", "header_row": 1, "extraction_template_id": str(extraction_template.id)})
        assert headers_response.status_code == 200
        assert headers_response.json()["suggestions_approved"] is False
        mapping = client.put(f"/api/export-templates/{workbook_id}/mapping", headers=headers, json={
            "extraction_template_id": str(extraction_template.id), "worksheet": "Client Data", "header_row": 1,
            "start_row": 2, "columns": [
                {"field_path": "identifier", "label": "Record No.", "data_type": "string", "required": True, "column_index": 1},
                {"field_path": "person_name", "label": "Name", "data_type": "string", "required": True, "column_index": 2},
            ]})
        assert mapping.status_code == 200 and mapping.json()["mapping_approved"] is True
        created = client.post(f"/api/projects/{project.id}/exports", headers=headers, json={
            "mode": "verified", "extraction_template_id": str(extraction_template.id),
            "client_template_id": workbook_id, "record_ids": [str(approved.id), str(unresolved.id)],
            "output_filename": "client-records.xlsx"})
        assert created.status_code == 202, created.text
        export_id = created.json()["job_id"]
        assert created.json()["summary"]["included_count"] == 1
        assert created.json()["summary"]["excluded_total"] == 1
        assert worker.execute(UUID(export_id), "test-worker") is True, db.get(ExportJob, UUID(export_id)).error_message
        download = client.get(f"/api/exports/{export_id}/download")
        assert download.status_code == 200
        exported = load_workbook(io.BytesIO(download.content), data_only=False)
        assert exported.sheetnames == ["Client Data", "Unrelated"]
        assert exported["Client Data"]["A2"].value == "000731"
        assert exported["Client Data"]["B2"].value == "\u00c9lodie"
        assert exported["Client Data"]["C2"].value == '=A2&" "&B2'
        assert exported["Unrelated"]["A1"].value == "Preserved sheet"
        assert exported["Unrelated"]["B1"].value == "=1+1"
        exported.close()

        draft = client.post(f"/api/projects/{project.id}/exports", headers=headers, json={
            "mode": "draft", "extraction_template_id": str(extraction_template.id),
            "record_ids": [str(approved.id), str(unresolved.id)], "include_issues": True,
            "output_filename": "draft-output.xlsx"})
        assert draft.status_code == 202 and draft.json()["summary"]["included_count"] == 2
        draft_id = draft.json()["job_id"]
        assert worker.execute(UUID(draft_id), "test-worker") is True
        draft_download = client.get(f"/api/exports/{draft_id}/download")
        draft_book = load_workbook(io.BytesIO(draft_download.content), data_only=False)
        assert draft_book["Records"].max_row == 3
        assert draft_book["Review issues"].max_row >= 2
        draft_book.close()

        workbook_row = db.get(ClientWorkbookTemplate, UUID(workbook_id))
        captured_mapping = mapping.json()["mapping_config"]
        batch = BulkUploadBatch(
            project_id=project.id,
            created_by_user_id=manager.id,
            extraction_template_id=extraction_template.id,
            extraction_template_version=extraction_template.version,
            client_template_id=workbook_row.id,
            expected_file_count=3,
            status="completed",
            summary={"configuration_snapshot": {
                "extraction_template": {"id": str(extraction_template.id), "version": extraction_template.version},
                "client_workbook": {
                    "id": str(workbook_row.id),
                    "original_filename": workbook_row.original_filename,
                    "storage_path": workbook_row.storage_path,
                    "mapping_config": captured_mapping,
                    "mapping_version": "test-snapshot",
                },
            }},
        )
        db.add(batch)
        db.flush()
        db.add_all([
            BulkUploadItem(batch_id=batch.id, project_id=project.id, document_id=document.id,
                manifest_index=0, original_filename=document.original_filename,
                status="uploaded", processing_status="completed"),
            BulkUploadItem(batch_id=batch.id, project_id=project.id, manifest_index=1,
                original_filename="failed.pdf", status="failed", processing_status="failed"),
        ])
        db.flush()
        batch_monitor = client.get(f"/api/bulk-batches/{batch.id}/monitor", headers=headers)
        assert batch_monitor.status_code == 200
        assert batch_monitor.json()["counts"]["total"] == 3
        changed_mapping = dict(workbook_row.mapping_config)
        changed_mapping["columns"] = [
            {**column, "column_index": 3 - column["column_index"]}
            for column in changed_mapping["columns"]
        ]
        workbook_row.mapping_config = changed_mapping
        db.commit()
        partial_request = {
            "mode": "verified",
            "extraction_template_id": str(extraction_template.id),
            "client_template_id": workbook_id,
            "batch_id": str(batch.id),
            "output_filename": "batch-client-records.xlsx",
        }
        incomplete_item = db.scalar(
            select(BulkUploadItem).where(
                BulkUploadItem.batch_id == batch.id,
                BulkUploadItem.manifest_index == 1,
            )
        )
        incomplete_item.status = "uploaded"
        incomplete_item.processing_status = "pending"
        assert client.post(f"/api/projects/{project.id}/exports", headers=headers,
                           json=partial_request).status_code == 409
        incomplete_item.status = "failed"
        incomplete_item.processing_status = "failed"
        blocked_partial = client.post(f"/api/projects/{project.id}/exports", headers=headers,
                                      json=partial_request)
        assert blocked_partial.status_code == 409
        batch_created = client.post(f"/api/projects/{project.id}/exports", headers=headers,
                                    json={**partial_request, "allow_partial": True})
        assert batch_created.status_code == 202, batch_created.text
        batch_export_id = batch_created.json()["job_id"]
        assert batch_created.json()["summary"]["batch_document_counts"] == {
            "total": 3, "included": 1, "excluded": 2,
            "failed_or_cancelled": 1, "not_completed": 2, "duplicates": 0,
        }
        assert worker.execute(UUID(batch_export_id), "test-worker") is True
        batch_download = client.get(f"/api/exports/{batch_export_id}/download")
        assert batch_download.status_code == 200
        batch_book = load_workbook(io.BytesIO(batch_download.content), data_only=False)
        assert batch_book["Client Data"]["A2"].value == "000731"
        assert batch_book["Client Data"]["B2"].value == "\u00c9lodie"
        batch_book.close()

        viewer_client = TestClient(app)
        viewer_login = viewer_client.post("/api/auth/login", json={"email": viewer.email, "password": "export viewer test passphrase"})
        assert viewer_login.status_code == 200
        assert viewer_client.get(f"/api/exports/{export_id}").status_code == 403
        assert viewer_client.post(f"/api/projects/{project.id}/exports", headers={
            "X-CSRF-Token": viewer_login.json()["csrf_token"]}, json={
                "mode": "verified", "extraction_template_id": str(extraction_template.id)}).status_code == 403
    finally:
        if export_id:
            stored_job = db.get(ExportJob, UUID(export_id))
            if stored_job and stored_job.artifact_path:
                (tmp_path / stored_job.artifact_path).unlink(missing_ok=True)
        if batch_export_id:
            stored_job = db.get(ExportJob, UUID(batch_export_id))
            if stored_job and stored_job.artifact_path:
                (tmp_path / stored_job.artifact_path).unlink(missing_ok=True)
        app.dependency_overrides.pop(get_db, None)
        outer.rollback()
        db.close()
        connection.close()


def test_public_benchmark_persisted_extraction_batch_client_export(monkeypatch, tmp_path):
    connection = engine.connect()
    outer = connection.begin()
    db = SessionLocal(bind=connection, join_transaction_mode="create_savepoint")
    monkeypatch.setattr(export_api.storage_service, "root", tmp_path)
    monkeypatch.setattr(worker, "SessionLocal", lambda: Session(
        bind=connection, join_transaction_mode="create_savepoint"))

    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    client = TestClient(app)
    export_id = None
    workbook_template_id = None
    try:
        project = db.scalar(select(Project).where(
            Project.name == "Milestone 2B Public Benchmark Verification"))
        document = db.scalar(select(Document).where(
            Document.project_id == project.id,
            Document.original_filename == "FRA_VAL_001_REF_001.png"))
        assert project is not None and document is not None

        result = db.scalar(
            select(ExtractionResult)
            .where(
                ExtractionResult.document_id == document.id,
                ExtractionResult.fields["heading"]["raw_value"].astext == "PROVINCE",
            )
            .order_by(ExtractionResult.created_at.desc())
        )
        assert result is not None
        template = db.get(ExtractionTemplate, result.template_id)
        assert template is not None and template.is_approved

        manager = User(
            email=f"public-export-{uuid4()}@example.test",
            password_hash=hash_password("public export test passphrase"),
            global_role="user",
            is_active=True,
        )
        db.add(manager)
        db.flush()
        db.add(ProjectMembership(
            project_id=project.id,
            user_id=manager.id,
            role="project_manager",
        ))
        db.commit()

        login = client.post("/api/auth/login", json={
            "email": manager.email,
            "password": "public export test passphrase",
        })
        assert login.status_code == 200
        csrf = login.json()["csrf_token"]
        headers = {"X-CSRF-Token": csrf}

        columns = flatten_schema(template.field_schema.get("fields", []))
        assert columns and any(column["field_path"] == "heading" for column in columns)
        source = Workbook()
        target = source.active
        target.title = "Client Records"
        for column in columns:
            target.cell(1, columns.index(column) + 1, column["label"])
        heading_index = next(index + 1 for index, column in enumerate(columns)
                             if column["field_path"] == "heading")
        target.cell(2, heading_index).number_format = "@"
        source.create_sheet("Client Notes")["A1"] = "Retained client worksheet"
        template_bytes = io.BytesIO()
        source.save(template_bytes)
        source.close()
        original_template = template_bytes.getvalue()
        uploaded_template = client.post(
            f"/api/projects/{project.id}/export-templates/upload",
            headers=headers,
            files={"file": ("public-client-template.xlsx", original_template,
                            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        assert uploaded_template.status_code == 201, uploaded_template.text
        workbook_template_id = uploaded_template.json()["id"]
        mapping_response = client.put(
            f"/api/export-templates/{workbook_template_id}/mapping",
            headers=headers,
            json={
                "extraction_template_id": str(template.id),
                "worksheet": "Client Records",
                "header_row": 1,
                "start_row": 2,
                "columns": [
                    {**column, "column_index": index + 1}
                    for index, column in enumerate(columns)
                ],
            },
        )
        assert mapping_response.status_code == 200, mapping_response.text
        created_batch = client.post(
            f"/api/projects/{project.id}/bulk-batches",
            headers=headers,
            json={
                "expected_file_count": 1,
                "expected_total_size": document.file_size,
                "extraction_template_id": str(template.id),
                "extraction_template_version": template.version,
                "client_template_id": workbook_template_id,
                "recognition_config": {"language": "fr", "text_mode": "printed", "quality": "clear"},
            },
        )
        assert created_batch.status_code == 201, created_batch.text
        batch_id = UUID(created_batch.json()["batch_id"])
        batch = db.get(BulkUploadBatch, batch_id)
        batch.status = "completed"
        db.add(BulkUploadItem(
            batch_id=batch.id,
            project_id=project.id,
            document_id=document.id,
            manifest_index=0,
            original_filename=document.original_filename,
            status="uploaded",
            processing_status="completed",
        ))
        db.commit()
        created = client.post(
            f"/api/projects/{project.id}/exports",
            headers=headers,
            json={
                "mode": "draft",
                "extraction_template_id": str(template.id),
                "client_template_id": workbook_template_id,
                "batch_id": str(batch.id),
                "output_filename": "public-benchmark-chain.xlsx",
            },
        )
        assert created.status_code == 202, created.text
        export_id = created.json()["job_id"]
        assert worker.execute(UUID(export_id), "public-export-test") is True

        download = client.get(f"/api/exports/{export_id}/download")
        assert download.status_code == 200
        workbook = load_workbook(io.BytesIO(download.content), data_only=False)
        assert workbook.sheetnames == ["Client Records", "Client Notes"]
        assert workbook["Client Records"].cell(1, heading_index).value == columns[heading_index - 1]["label"]
        assert workbook["Client Records"].cell(2, heading_index).value == "PROVINCE"
        assert workbook["Client Records"].cell(2, heading_index).number_format == "@"
        assert workbook["Client Notes"]["A1"].value == "Retained client worksheet"
        workbook.close()
        original_download = client.get(f"/api/export-templates/{workbook_template_id}/original")
        assert original_download.status_code == 200
        assert original_download.content == original_template
    finally:
        if export_id:
            stored_job = db.get(ExportJob, UUID(export_id))
            if stored_job and stored_job.artifact_path:
                (tmp_path / stored_job.artifact_path).unlink(missing_ok=True)
        app.dependency_overrides.pop(get_db, None)
        outer.rollback()
        db.close()
        connection.close()
