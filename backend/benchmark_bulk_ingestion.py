"""Staged synthetic bulk-upload capacity check. It does not invoke OCR or LLM inference."""
import io
import time
import tempfile
from uuid import uuid4

from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy.orm import Session

from app.api import bulk as bulk_api
from app.database.connection import engine, get_db
from app.database.models import Project, ProjectMembership, User
from app.main import app
from app.services.auth import hash_password


def png_bytes(index: int) -> bytes:
    image = Image.new("RGB", (32 + index % 7, 32), (
        index % 255, (index * 3) % 255, (index * 7) % 255,
    ))
    output = io.BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def main():
    try:
        import psutil
        process = psutil.Process()
    except Exception:
        process = None

    connection = engine.connect()
    outer = connection.begin()
    db = Session(bind=connection, join_transaction_mode="create_savepoint")

    with tempfile.TemporaryDirectory(prefix="bulk-ingestion-benchmark-") as directory:
        from pathlib import Path
        root = Path(directory)
        bulk_api.storage_service.root = root
        def override_db():
            yield db
        app.dependency_overrides[get_db] = override_db
        client = TestClient(app)
        try:
            manager = User(email=f"bulk-benchmark-{uuid4()}@example.test",
                           password_hash=hash_password("bulk benchmark passphrase"),
                           global_role="user", is_active=True)
            project = Project(name=f"Bulk benchmark {uuid4()}", languages=["fr"])
            db.add_all([manager, project])
            db.flush()
            db.add(ProjectMembership(project_id=project.id, user_id=manager.id, role="project_manager"))
            db.commit()
            login = client.post("/api/auth/login", json={
                "email": manager.email,
                "password": "bulk benchmark passphrase",
            })
            csrf = login.json()["csrf_token"]
            headers = {"X-CSRF-Token": csrf}

            for count in (10, 100, 500, 1000):
                started = time.perf_counter()
                created = client.post(f"/api/projects/{project.id}/bulk-batches", headers=headers, json={
                    "expected_file_count": count,
                    "expected_total_size": count * 300,
                })
                created.raise_for_status()
                batch_id = created.json()["batch_id"]
                uploaded = duplicates = failed = 0
                for index in range(count):
                    payload = png_bytes(index)
                    response = client.post(
                        f"/api/bulk-batches/{batch_id}/files",
                        headers=headers,
                        data={"manifest_index": str(index), "duplicate_decision": "record_duplicate"},
                        files={"file": (f"synthetic-{index}.png", payload, "image/png")},
                    )
                    if response.status_code == 201:
                        if response.json()["status"] == "duplicate":
                            duplicates += 1
                        else:
                            uploaded += 1
                    else:
                        failed += 1
                elapsed = time.perf_counter() - started
                detail = client.get(f"/api/bulk-batches/{batch_id}")
                ram_mb = process.memory_info().rss / 1024 / 1024 if process else None
                line = (
                    f"{count}: elapsed={elapsed:.3f}s, uploaded={uploaded}, "
                    f"duplicates={duplicates}, failed={failed}, "
                    f"items={detail.json()['uploaded_count'] + detail.json()['failed_count']}"
                )
                if ram_mb is not None:
                    line += f", process_rss_mb={ram_mb:.1f}"
                print(line)
        finally:
            app.dependency_overrides.pop(get_db, None)
            outer.rollback()
            db.close()
            connection.close()


if __name__ == "__main__":
    main()
