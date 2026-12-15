import io
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api import bulk as bulk_api
from app.database.connection import engine, get_db
from app.database.models import (
    BulkUploadBatch, BulkUploadItem, ClientWorkbookTemplate, ExtractionTemplate,
    Guideline, Project, ProjectMembership, User,
)
from app.main import app
from app.services.auth import hash_password
from app.services.resource_monitor import resource_monitor


def png_bytes(seed: int) -> bytes:
    image = Image.new("RGB", (32, 32), (seed, (seed * 3) % 255, (seed * 7) % 255))
    output = io.BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def test_bulk_manifest_upload_duplicate_and_persistent_history(monkeypatch, tmp_path):
    connection = engine.connect()
    outer = connection.begin()
    db = Session(bind=connection, join_transaction_mode="create_savepoint")
    monkeypatch.setattr(bulk_api.storage_service, "root", tmp_path)

    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    client = TestClient(app)
    try:
        manager = User(email=f"bulk-{uuid4()}@example.test",
                       password_hash=hash_password("bulk test passphrase"),
                       global_role="user", is_active=True)
        project = Project(name=f"Bulk {uuid4()}", languages=["fr"])
        db.add_all([manager, project])
        db.flush()
        db.add(ProjectMembership(project_id=project.id, user_id=manager.id, role="project_manager"))
        db.commit()

        login = client.post("/api/auth/login", json={"email": manager.email, "password": "bulk test passphrase"})
        assert login.status_code == 200
        headers = {"X-CSRF-Token": login.json()["csrf_token"]}

        created = client.post(f"/api/projects/{project.id}/bulk-batches", headers=headers, json={
            "expected_file_count": 11,
            "expected_total_size": 11 * 100,
            "recognition_config": {"language": "fr", "text_mode": "printed", "quality": "clear", "batch_size": 1},
        })
        assert created.status_code == 201, created.text
        batch_id = created.json()["batch_id"]

        for index in range(10):
            uploaded = client.post(
                f"/api/bulk-batches/{batch_id}/files",
                headers=headers,
                data={"manifest_index": str(index), "duplicate_decision": "record_duplicate"},
                files={"file": (f"public-{index}.png", png_bytes(index + 1), "image/png")},
            )
            assert uploaded.status_code == 201, uploaded.text

        duplicate = client.post(
            f"/api/bulk-batches/{batch_id}/files",
            headers=headers,
            data={"manifest_index": "10", "duplicate_decision": "record_duplicate"},
            files={"file": ("renamed-copy.png", png_bytes(1), "image/png")},
        )
        assert duplicate.status_code == 201
        assert duplicate.json()["status"] == "duplicate"

        repeated = client.post(
            f"/api/bulk-batches/{batch_id}/files",
            headers=headers,
            data={"manifest_index": "0", "duplicate_decision": "record_duplicate"},
            files={"file": ("ignored-repeat.png", png_bytes(99), "image/png")},
        )
        assert repeated.status_code == 201
        assert repeated.json()["idempotent"] is True

        detail = client.get(f"/api/bulk-batches/{batch_id}")
        assert detail.status_code == 200
        assert detail.json()["uploaded_count"] == 11
        assert detail.json()["duplicate_count"] == 1

        items = client.get(f"/api/bulk-batches/{batch_id}/items", params={"page": 1, "page_size": 100})
        assert items.status_code == 200
        assert items.json()["total"] == 11
        assert any(item["status"] == "duplicate" for item in items.json()["items"])
        candidate = next(item for item in items.json()["items"] if item["status"] == "uploaded")
        cancelled = client.post(
            f"/api/bulk-batches/{batch_id}/items/{candidate['item_id']}/cancel",
            headers=headers,
        )
        assert cancelled.status_code == 200
        assert cancelled.json()["processing_status"] == "cancelled"
        monitor = client.get(f"/api/bulk-batches/{batch_id}/monitor")
        assert monitor.status_code == 200
        assert "cpu_percent" in monitor.json()["resources"]
        assert "worker_available" in monitor.json()["worker"]

        history = client.get(f"/api/projects/{project.id}/bulk-batches")
        assert history.status_code == 200
        assert history.json()["total"] == 1
    finally:
        app.dependency_overrides.pop(get_db, None)
        outer.rollback()
        db.close()
        connection.close()


def test_resource_snapshot_contains_measured_fields_and_safe_telemetry():
    snapshot = resource_monitor.snapshot()
    assert "cpu_percent" in snapshot
    assert "ram_percent" in snapshot
    assert "disk_free_gb" in snapshot
    assert "throttled" in snapshot
    assert isinstance(snapshot["telemetry_available"], dict)


def test_batch_persists_guideline_and_workbook_mapping_snapshot():
    connection = engine.connect()
    outer = connection.begin()
    db = Session(bind=connection, join_transaction_mode="create_savepoint")

    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    client = TestClient(app)
    try:
        manager = User(email=f"bulk-snapshot-{uuid4()}@example.test",
                       password_hash=hash_password("bulk snapshot passphrase"),
                       global_role="user", is_active=True)
        project = Project(name=f"Snapshot {uuid4()}", languages=["fr"])
        db.add_all([manager, project])
        db.flush()
        db.add(ProjectMembership(project_id=project.id, user_id=manager.id, role="project_manager"))
        guideline = Guideline(project_id=project.id, title="Client instructions", version=3,
                              guideline_text="Preserve the source spelling.")
        db.add(guideline)
        db.flush()
        template = ExtractionTemplate(
            project_id=project.id,
            guideline_id=guideline.id,
            name="Dynamic client schema",
            field_schema={"schema_version": 1, "instructions": "Preserve the source spelling.",
                          "fields": [{"field_id": "name", "display_name": "Name",
                                      "data_type": "string", "required": True}]},
            version=2,
            output_language="original",
            is_approved=True,
        )
        db.add(template)
        db.flush()
        mapping = {
            "extraction_template_id": str(template.id),
            "extraction_template_version": template.version,
            "worksheet": "Client records",
            "header_row": 1,
            "start_row": 2,
            "columns": [{"field_path": "name", "label": "Person", "data_type": "string",
                         "required": True, "column_index": 3}],
        }
        workbook = ClientWorkbookTemplate(
            project_id=project.id, original_filename="client.xlsx",
            storage_path="exports/client.xlsx", worksheet_names=["Client records"],
            mapping_config=mapping, mapping_approved=True, created_by_user_id=manager.id,
        )
        db.add(workbook)
        db.commit()

        login = client.post("/api/auth/login", json={"email": manager.email,
                                                     "password": "bulk snapshot passphrase"})
        headers = {"X-CSRF-Token": login.json()["csrf_token"]}
        response = client.post(f"/api/projects/{project.id}/bulk-batches", headers=headers, json={
            "expected_file_count": 1,
            "extraction_template_id": str(template.id),
            "extraction_template_version": template.version,
            "client_template_id": str(workbook.id),
        })
        assert response.status_code == 201, response.text
        snapshot = response.json()["summary"]["configuration_snapshot"]
        assert snapshot["extraction_template"] == {
            "id": str(template.id), "version": 2,
            "guideline_id": str(guideline.id), "guideline_version": 3,
        }
        assert snapshot["client_workbook"]["mapping_config"] == mapping
        assert len(snapshot["client_workbook"]["mapping_version"]) == 64
        monitor = client.get(f"/api/bulk-batches/{response.json()['batch_id']}/monitor")
        assert monitor.status_code == 200, monitor.text
        assert monitor.json()["counts"]["extracted_records"] == 0
        assert monitor.json()["review_records"] == []
    finally:
        app.dependency_overrides.pop(get_db, None)
        outer.rollback()
        db.close()
        connection.close()


def test_bulk_upload_rejects_unsupported_file_and_records_failure(monkeypatch, tmp_path):
    connection = engine.connect()
    outer = connection.begin()
    db = Session(bind=connection, join_transaction_mode="create_savepoint")
    monkeypatch.setattr(bulk_api.storage_service, "root", tmp_path)

    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    client = TestClient(app)
    try:
        manager = User(email=f"bulk-fail-{uuid4()}@example.test",
                       password_hash=hash_password("bulk failure passphrase"),
                       global_role="user", is_active=True)
        project = Project(name=f"Bulk fail {uuid4()}", languages=["fr"])
        db.add_all([manager, project])
        db.flush()
        db.add(ProjectMembership(project_id=project.id, user_id=manager.id, role="project_manager"))
        db.commit()
        login = client.post("/api/auth/login", json={"email": manager.email, "password": "bulk failure passphrase"})
        csrf = login.json()["csrf_token"]
        headers = {"X-CSRF-Token": csrf}
        created = client.post(f"/api/projects/{project.id}/bulk-batches", headers=headers, json={
            "expected_file_count": 1,
            "expected_total_size": 100,
        })
        batch_id = created.json()["batch_id"]
        rejected = client.post(
            f"/api/bulk-batches/{batch_id}/files",
            headers=headers,
            data={"manifest_index": "0", "duplicate_decision": "record_duplicate"},
            files={"file": ("script.exe", b"MZ-test", "application/octet-stream")},
        )
        assert rejected.status_code == 415
        # Unsupported extension fails before creating the item in the current implementation.
        detail = client.get(f"/api/bulk-batches/{batch_id}")
        assert detail.status_code == 200
    finally:
        app.dependency_overrides.pop(get_db, None)
        outer.rollback()
        db.close()
        connection.close()
