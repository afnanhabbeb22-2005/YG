from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from app.main import app
from app.database.connection import engine, get_db
from app.database.models import Project, User, UserSession, ProjectMembership, ExtractionAuditEvent
from app.services.auth import hash_password, verify_password

def test_scrypt_password_hash_is_salted_and_verified():
    first, second = hash_password("correct horse battery staple"), hash_password("correct horse battery staple")
    assert first != second
    assert verify_password("correct horse battery staple", first)
    assert not verify_password("wrong password", first)

def test_login_admin_membership_scoping_csrf_expiry_and_logout():
    connection = engine.connect(); outer = connection.begin()
    db = Session(bind=connection, join_transaction_mode="create_savepoint")
    def override_db(): yield db
    app.dependency_overrides[get_db] = override_db
    try:
        admin = User(email=f"admin-{uuid4()}@example.test", password_hash=hash_password("administrator test passphrase"),
                     global_role="administrator", is_active=True)
        project = Project(name=f"private-{uuid4()}", languages=["fr"])
        db.add_all([admin, project]); db.commit()
        client = TestClient(app)
        invalid_session = TestClient(app); invalid_session.cookies.set("hdai_session", "invalid-token", path="/api")
        assert invalid_session.get("/api/auth/me").status_code == 401
        assert client.post("/api/auth/login", json={"email": admin.email, "password": "wrong password"}).status_code == 401
        login = client.post("/api/auth/login", json={"email": admin.email, "password": "administrator test passphrase"})
        assert login.status_code == 200 and "password_hash" not in login.text
        csrf = login.json()["csrf_token"]
        assert "hdai_session" in client.cookies and client.cookies.get("hdai_session") not in login.text
        me = client.get("/api/auth/me"); assert me.status_code == 200 and me.json()["user"]["id"] == str(admin.id)
        # A second administrator exercises explicit account activation and membership assignment.
        second = User(email=f"root-{uuid4()}@example.test", password_hash=hash_password("root test passphrase"),
                      global_role="administrator", is_active=True)
        db.add(second); db.commit()
        admin_client = TestClient(app)
        root_login = admin_client.post("/api/auth/login", json={"email": second.email, "password": "root test passphrase"})
        root_csrf = root_login.json()["csrf_token"]
        created = admin_client.post("/api/auth/users", headers={"X-CSRF-Token": root_csrf},
            json={"email": f"viewer-{uuid4()}@example.test", "password": "viewer test passphrase"})
        assert created.status_code == 201 and created.json()["is_active"] is False
        viewer_id, viewer_email = created.json()["id"], created.json()["email"]
        activated = admin_client.patch(f"/api/auth/users/{viewer_id}/activation", headers={"X-CSRF-Token": root_csrf},
                                       json={"is_active": True})
        assert activated.status_code == 200
        assigned = admin_client.put(f"/api/auth/projects/{project.id}/memberships/{viewer_id}",
            headers={"X-CSRF-Token": root_csrf}, json={"role": "viewer"})
        assert assigned.status_code == 200
        assert admin_client.get(f"/api/auth/projects/{project.id}/memberships").json()[0]["user_id"] == viewer_id
        viewer = TestClient(app)
        viewer_login = viewer.post("/api/auth/login", json={"email": viewer_email, "password": "viewer test passphrase"})
        assert viewer_login.status_code == 200
        assert viewer.get(f"/api/projects/{project.id}").status_code == 200
        assert viewer.get(f"/api/projects/{uuid4()}").status_code == 404
        assert viewer.post("/api/projects", headers={"X-CSRF-Token": viewer_login.json()["csrf_token"]},
                           json={"name": "unauthorized", "languages": ["fr"]}).status_code == 404
        assert viewer.post(f"/api/projects/{project.id}/guidelines", json={"title": "x", "guideline_text": "x"},
                           headers={"X-CSRF-Token": viewer_login.json()["csrf_token"]}).status_code == 403
        assert viewer.post("/api/auth/logout", headers={"X-CSRF-Token": viewer_login.json()["csrf_token"]}).status_code == 200
        assert viewer.get("/api/auth/me").status_code == 401
        active_viewer = TestClient(app)
        assert active_viewer.post("/api/auth/login", json={"email": viewer_email, "password": "viewer test passphrase"}).status_code == 200
        deactivated = admin_client.patch(f"/api/auth/users/{viewer_id}/activation",
            headers={"X-CSRF-Token": root_csrf}, json={"is_active": False})
        assert deactivated.status_code == 200 and active_viewer.get("/api/auth/me").status_code == 401
        session = db.scalar(select(UserSession).where(UserSession.user_id == second.id))
        session.expires_at = session.expires_at.replace(year=2000); db.commit()
        assert admin_client.get("/api/auth/me").status_code == 401

        event = ExtractionAuditEvent(project_id=project.id, action="fixture", evidence=[])
        db.add(event); db.commit()
        with pytest.raises(DBAPIError):
            with db.begin_nested():
                db.execute(update(ExtractionAuditEvent).where(ExtractionAuditEvent.id == event.id).values(action="tampered"))
        db.refresh(event)
        assert event.action == "fixture"
    finally:
        app.dependency_overrides.clear(); db.close(); outer.rollback(); connection.close()
