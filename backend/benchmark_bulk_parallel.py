"""Synthetic upload benchmark comparing sequential and three-worker batch registration.

This measures ingestion only. It does not invoke OCR, HTR, extraction or Excel generation.
"""
import io
import argparse
import time
import tempfile
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from fastapi.testclient import TestClient
from PIL import Image

from app.api import bulk as bulk_api
from app.database.connection import SessionLocal
from app.database.models import (Project, ProjectMembership, User, Document, BulkUploadBatch,
                                 BulkUploadItem)
from app.main import app
from sqlalchemy import delete
from app.services.auth import hash_password


def png_bytes(index: int) -> bytes:
    image = Image.new("RGB", (24, 24), (index % 255, (index * 5) % 255, (index * 9) % 255))
    output = io.BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--include-1000", action="store_true")
    args = parser.parse_args()
    stages = [10, 50, 100, 250, 500]
    if args.include_1000:
        stages.append(1000)
    db = SessionLocal()
    with tempfile.TemporaryDirectory(prefix="bulk-7b-benchmark-") as directory:
        from pathlib import Path
        bulk_api.storage_service.root = Path(directory)

        client = TestClient(app)
        try:
            manager = User(email=f"bulk-7b-{uuid4()}@example.test",
                           password_hash=hash_password("bulk 7b benchmark"),
                           global_role="user", is_active=True)
            project = Project(name=f"Bulk 7B {uuid4()}", languages=["fr"])
            db.add_all([manager, project])
            db.flush()
            db.add(ProjectMembership(project_id=project.id, user_id=manager.id, role="project_manager"))
            db.commit()
            login = client.post("/api/auth/login", json={
                "email": manager.email,
                "password": "bulk 7b benchmark",
            })
            headers = {"X-CSRF-Token": login.json()["csrf_token"]}

            for count in stages:
                for concurrency in (1, 3):
                    created = client.post(f"/api/projects/{project.id}/bulk-batches", headers=headers, json={
                        "expected_file_count": count,
                        "expected_total_size": count * 300,
                    })
                    created.raise_for_status()
                    batch_id = created.json()["batch_id"]

                    def upload(index):
                        return client.post(
                            f"/api/bulk-batches/{batch_id}/files",
                            headers=headers,
                            data={"manifest_index": str(index), "duplicate_decision": "record_duplicate"},
                            files={"file": (f"parallel-{index}.png", png_bytes(index), "image/png")},
                        )

                    started = time.perf_counter()
                    if concurrency == 1:
                        responses = [upload(index) for index in range(count)]
                    else:
                        with ThreadPoolExecutor(max_workers=concurrency) as pool:
                            responses = list(pool.map(upload, range(count)))
                    elapsed = time.perf_counter() - started
                    failures = sum(response.status_code != 201 for response in responses)
                    status_counts = {}
                    for response in responses:
                        status_counts[response.status_code] = status_counts.get(response.status_code, 0) + 1
                    print(
                        f"{count} files, concurrency={concurrency}: "
                        f"{elapsed:.3f}s, failures={failures}, "
                        f"{count / elapsed:.1f} uploads/s, statuses={status_counts}"
                    )
        finally:
            project_id = project.id
            db.execute(delete(BulkUploadItem).where(BulkUploadItem.project_id == project_id))
            db.execute(delete(BulkUploadBatch).where(BulkUploadBatch.project_id == project_id))
            db.execute(delete(Document).where(Document.project_id == project_id))
            db.execute(delete(ProjectMembership).where(ProjectMembership.project_id == project_id))
            db.execute(delete(Project).where(Project.id == project_id))
            db.execute(delete(User).where(User.id == manager.id))
            db.commit()
            db.close()


if __name__ == "__main__":
    main()
