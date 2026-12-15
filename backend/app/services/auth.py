"""Password, opaque-session and project permission primitives."""
import base64
import binascii
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database.connection import get_db
from app.database.models import (ClientWorkbookTemplate, Document, DocumentPage, ExportJob,
                                 ExtractionResult, ExtractionTemplate, Guideline, ProcessingJob,
                                 ProjectMembership, User, UserSession, BulkUploadBatch)

SESSION_COOKIE = "hdai_session"
CSRF_COOKIE = "hdai_csrf"
SESSION_SECONDS = max(1, min(int(settings.AUTH_SESSION_HOURS), 24)) * 3600

PERMISSIONS = {
    "project_manager": {"project.read", "project.manage", "document.read", "document.upload", "document.process",
        "recognition.read", "recognition.run", "guideline.read", "guideline.manage", "extraction.run",
        "record.read", "record.review", "record.approve", "audit.read", "export.create", "export.read"},
    "reviewer": {"project.read", "document.read", "recognition.read", "guideline.read", "record.read",
        "record.review", "record.approve", "audit.read"},
    "viewer": {"project.read", "document.read", "recognition.read", "guideline.read", "record.read", "audit.read"},
}


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _unb64(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def hash_password(password: str) -> str:
    if not 12 <= len(password) <= 256:
        raise ValueError("Password must contain 12 to 256 characters")
    salt = secrets.token_bytes(16)
    n, r, p = 1 << 15, 8, 1
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=32,
                            maxmem=64 * 1024 * 1024)
    return f"scrypt${n}${r}${p}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, encoded: str | None) -> bool:
    try:
        scheme, n, r, p, salt, expected = (encoded or "").split("$", 5)
        n, r, p = int(n), int(r), int(p)
        if scheme != "scrypt" or n > (1 << 18) or r > 16 or p > 4:
            raise ValueError("unsupported password hash")
        actual = hashlib.scrypt(password.encode("utf-8"), salt=_unb64(salt), n=n, r=r, p=p,
                                dklen=len(_unb64(expected)), maxmem=128 * 1024 * 1024)
        return hmac.compare_digest(actual, _unb64(expected))
    except (ValueError, TypeError, MemoryError, binascii.Error):
        # Comparable work for unknown accounts reduces account enumeration by timing.
        if encoded is None:
            salt = b"historical-ai-dummy-salt"
            hashlib.scrypt(password.encode("utf-8"), salt=salt, n=1 << 15, r=8, p=1,
                           dklen=32, maxmem=64 * 1024 * 1024)
        return False


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def project_permissions(role: str | None, is_admin: bool = False) -> list[str]:
    if is_admin:
        return sorted({permission for permissions in PERMISSIONS.values() for permission in permissions}
                      | {"system.admin", "membership.manage", "account.manage"})
    return sorted(PERMISSIONS.get(role or "", set()))


def has_permission(user: User, role: str | None, permission: str) -> bool:
    return user.global_role == "administrator" or permission in PERMISSIONS.get(role or "", set())


def get_project_role(db: Session, user: User, project_id: UUID) -> str | None:
    if user.global_role == "administrator":
        return "administrator"
    return db.scalar(select(ProjectMembership.role).where(ProjectMembership.user_id == user.id,
                                                           ProjectMembership.project_id == project_id))


def get_current_session(request: Request, db: Session = Depends(get_db)) -> UserSession:
    raw = request.cookies.get(SESSION_COOKIE)
    if not raw:
        raise HTTPException(401, "Authentication required")
    session = db.scalar(select(UserSession).where(UserSession.token_hash == token_hash(raw)))
    now = datetime.now(timezone.utc)
    if not session or session.revoked_at is not None or session.expires_at <= now:
        raise HTTPException(401, "Session is invalid or expired")
    user = db.get(User, session.user_id)
    if not user or not user.is_active:
        if session.revoked_at is None:
            session.revoked_at = now
            db.commit()
        raise HTTPException(401, "Account is inactive")
    if session.last_seen_at < now - timedelta(minutes=5):
        session.last_seen_at = now
        db.commit()
    return session


def get_current_user(session: UserSession = Depends(get_current_session), db: Session = Depends(get_db)) -> User:
    user = db.get(User, session.user_id)
    if not user or not user.is_active:
        raise HTTPException(401, "Account is inactive")
    return user


def verify_csrf(request: Request, session: UserSession) -> None:
    header, cookie = request.headers.get("x-csrf-token"), request.cookies.get(CSRF_COOKIE)
    if not header or not cookie or not hmac.compare_digest(header, cookie) or not hmac.compare_digest(
            session.csrf_hash, token_hash(header)):
        raise HTTPException(403, "CSRF validation failed")


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.global_role != "administrator":
        raise HTTPException(403, "Administrator permission required")
    return user


async def _permission_for(request: Request, db: Session, user: User) -> tuple[UUID | None, str]:
    parts = request.url.path.strip("/").split("/")
    method = request.method.upper()
    permission = "project.read" if method in {"GET", "HEAD"} else "system.admin"
    project_id = None
    if len(parts) >= 3 and parts[:2] == ["api", "projects"]:
        try: project_id = UUID(parts[2])
        except ValueError:
            return None, "system.admin" if method == "POST" else "project.read"
        if method in {"GET", "HEAD"}: permission = "project.read"
        elif method == "PATCH": permission = "project.manage"
        if len(parts) > 3:
            leaf = parts[3]
            permission = {"guidelines": "guideline.manage" if method == "POST" else "guideline.read",
                         "templates": "guideline.manage" if method == "POST" else "guideline.read",
                         "export-templates": "export.create" if method in {"POST", "PUT"} else "export.read",
                         "exports": "export.create" if method == "POST" else "export.read",
                         "bulk-batches": "document.upload" if method == "POST" else "document.read",
                         "records": "record.read", "workspace": "document.read",
                         "workflow-summary": "record.read", "audit-events": "audit.read"}.get(leaf, permission)
    elif len(parts) >= 3 and parts[:2] == ["api", "bulk-batches"]:
        try:
            batch = db.get(BulkUploadBatch, UUID(parts[2]))
        except ValueError:
            batch = None
        project_id = batch.project_id if batch else None
        permission = "document.process" if method == "POST" else "document.read"
        if len(parts) > 3 and parts[3] == "files":
            permission = "document.upload"
    elif len(parts) >= 3 and parts[:2] == ["api", "documents"]:
        if parts[2] == "upload":
            try:
                form = await request.form()
                project_id = UUID(str(form.get("project_id", "")))
            except (ValueError, TypeError):
                project_id = None
            permission = "document.upload"
        else:
            try: doc = db.get(Document, UUID(parts[2]))
            except ValueError: doc = None
            if doc: project_id = doc.project_id
        if method == "POST" and parts[-1] in {"recognize", "render", "extract"}:
            permission = {"recognize": "recognition.run", "render": "document.process", "extract": "extraction.run"}[parts[-1]]
        elif method != "GET": permission = "document.process"
        elif parts[-1] == "recognition": permission = "recognition.read"
        else: permission = "document.read"
    elif len(parts) >= 3 and parts[:2] == ["api", "pages"]:
        try: page = db.get(DocumentPage, UUID(parts[2]))
        except ValueError: page = None
        if page:
            doc = db.get(Document, page.document_id); project_id = doc.project_id if doc else None
        permission = ("document.read" if method == "GET" else "document.process")
        if method == "GET" and len(parts) > 3 and parts[3] == "recognition": permission = "recognition.read"
    elif len(parts) >= 3 and parts[:2] == ["api", "jobs"]:
        try: job = db.get(ProcessingJob, UUID(parts[2]))
        except ValueError: job = None
        if job:
            doc = db.get(Document, job.document_id); project_id = doc.project_id if doc else None
            permission = ("project.read" if method == "GET" else
                          "document.process" if method == "DELETE" and job.job_type == "recognition" else
                          "extraction.run" if job.job_type == "extraction" else "recognition.run")
    elif len(parts) >= 3 and parts[:2] == ["api", "extraction-jobs"]:
        try: job = db.get(ProcessingJob, UUID(parts[2]))
        except ValueError: job = None
        if job:
            doc = db.get(Document, job.document_id); project_id = doc.project_id if doc else None
        permission = "record.read"
    elif len(parts) >= 3 and parts[:2] == ["api", "extraction-results"]:
        try: result = db.get(ExtractionResult, UUID(parts[2]))
        except ValueError: result = None
        if result:
            doc = db.get(Document, result.document_id); project_id = doc.project_id if doc else None
        permission = "record.read" if method == "GET" else "record.review"
        if method == "POST" and parts[-1] == "review":
            payload = await request.json()
            if payload.get("action") == "approve": permission = "record.approve"
    elif len(parts) >= 3 and parts[:2] == ["api", "guidelines"]:
        if parts[2] == "interpret" and method == "POST":
            payload = await request.json()
            try: guideline = db.get(Guideline, UUID(payload.get("guideline_id", "")))
            except ValueError: guideline = None
            project_id = guideline.project_id if guideline else None
            permission = "guideline.manage"
        else:
            try: guideline = db.get(Guideline, UUID(parts[2]))
            except ValueError: guideline = None
            project_id = guideline.project_id if guideline else None
            permission = "guideline.read" if method == "GET" else "guideline.manage"
    elif len(parts) >= 3 and parts[:2] == ["api", "templates"]:
        try: template = db.get(ExtractionTemplate, UUID(parts[2]))
        except ValueError: template = None
        project_id = template.project_id if template else None
        permission = "guideline.manage"
    elif len(parts) >= 3 and parts[:2] == ["api", "export-templates"]:
        try: workbook_template = db.get(ClientWorkbookTemplate, UUID(parts[2]))
        except ValueError: workbook_template = None
        project_id = workbook_template.project_id if workbook_template else None
        permission = "export.read" if method == "GET" else "export.create"
    elif len(parts) >= 3 and parts[:2] == ["api", "exports"]:
        try: export_job = db.get(ExportJob, UUID(parts[2]))
        except ValueError: export_job = None
        project_id = export_job.project_id if export_job else None
        permission = "export.create" if method == "POST" else "export.read"
    elif parts[:2] == ["api", "documents"] and len(parts) == 2:
        return None, "document.read"
    elif parts[:2] == ["api", "projects"] and len(parts) == 2:
        return None, "system.admin" if method == "POST" else "project.read"
    return project_id, permission


async def authorize_request(request: Request, db: Session = Depends(get_db),
                            user: User = Depends(get_current_user),
                            session: UserSession = Depends(get_current_session)) -> None:
    if request.method.upper() not in {"GET", "HEAD", "OPTIONS"}:
        verify_csrf(request, session)
    project_id, permission = await _permission_for(request, db, user)
    if user.global_role == "administrator":
        return
    if project_id is None:
        if permission in {"document.read", "project.read"}:
            return
        raise HTTPException(404, "Project not found")
    role = get_project_role(db, user, project_id)
    if role is None:
        raise HTTPException(404, "Project not found")
    if not has_permission(user, role, permission):
        raise HTTPException(403, "Insufficient project permission")
