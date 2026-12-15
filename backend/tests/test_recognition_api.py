from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app
from app.database.connection import get_db
from app.services.auth import authorize_request


class MissingRowsSession:
    def get(self, model, key):
        return None


def test_recognition_routes_are_documented_and_unknown_jobs_are_404():
    app.dependency_overrides[get_db] = lambda: MissingRowsSession()
    app.dependency_overrides[authorize_request] = lambda: None
    try:
        client = TestClient(app)
        paths = client.get("/openapi.json").json()["paths"]
        assert "/api/documents/{document_id}/recognize" in paths
        assert "/api/jobs/{job_id}" in paths
        response = client.get(f"/api/jobs/{uuid4()}")
        assert response.status_code == 404
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(authorize_request, None)
