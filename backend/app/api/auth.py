"""Cookie session authentication and explicit account/project administration."""
import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from app.config import settings
from app.database.connection import get_db, redis_client
from app.database.models import Project, ProjectMembership, User, UserSession
from app.services.auth import (CSRF_COOKIE, SESSION_COOKIE, SESSION_SECONDS, get_current_session,
    get_current_user, hash_password, project_permissions, require_admin, token_hash, verify_csrf, verify_password)

router = APIRouter(prefix="/api/auth", tags=["Authentication and access"])

class LoginBody(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=256)
    @field_validator("email")
    @classmethod
    def valid_email(cls, value):
        if "@" not in value or value.startswith("@") or value.endswith("@"): raise ValueError("Invalid email")
        return value
class CreateUserBody(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=12, max_length=256)
    global_role: str = "user"
    @field_validator("email")
    @classmethod
    def valid_email(cls, value):
        if "@" not in value or value.startswith("@") or value.endswith("@"): raise ValueError("Invalid email")
        return value
class ActiveBody(BaseModel):
    is_active: bool
class MembershipBody(BaseModel):
    role: str

def _csrf(request: Request, session: UserSession = Depends(get_current_session)):
    verify_csrf(request, session)

def _public_user(user):
    return {"id": str(user.id), "email": user.email, "global_role": user.global_role,
            "is_active": user.is_active, "created_at": user.created_at}

@router.post("/login")
def login(payload: LoginBody, request: Request, response: Response, db: Session = Depends(get_db)):
    try:
        import hashlib
        ip = request.client.host if request.client else "unknown"
        # Keep both the client address and normalized account in the bucket so one
        # test/user cannot exhaust the shared address allowance for every account.
        bucket = ip + ":" + payload.email.lower().strip()
        key = "auth:login:" + hashlib.sha256(bucket.encode()).hexdigest()[:32]
        count = redis_client.incr(key)
        if count == 1: redis_client.expire(key, 900)
        if count > 15: raise HTTPException(429, "Too many login attempts")
    except HTTPException: raise
    except Exception as exc:
        raise HTTPException(503, "Login temporarily unavailable") from exc
    email = payload.email.lower().strip()
    user = db.scalar(select(User).where(func.lower(User.email) == email))
    if not verify_password(payload.password, user.password_hash if user else None) or not user or not user.is_active:
        raise HTTPException(401, "Invalid email or password")
    raw, csrf = secrets.token_urlsafe(48), secrets.token_urlsafe(32)
    session = UserSession(user_id=user.id, token_hash=token_hash(raw), csrf_hash=token_hash(csrf),
        expires_at=datetime.now(timezone.utc) + timedelta(seconds=SESSION_SECONDS))
    db.add(session); db.commit()
    response.set_cookie(SESSION_COOKIE, raw, httponly=True, secure=settings.AUTH_COOKIE_SECURE,
        samesite="strict", path="/api", max_age=SESSION_SECONDS)
    response.set_cookie(CSRF_COOKIE, csrf, httponly=False, secure=settings.AUTH_COOKIE_SECURE,
        samesite="strict", path="/api", max_age=SESSION_SECONDS)
    return {"user": _public_user(user), "csrf_token": csrf, "expires_at": session.expires_at}

@router.post("/logout")
def logout(request: Request, response: Response, session: UserSession = Depends(get_current_session),
           db: Session = Depends(get_db)):
    verify_csrf(request, session)
    session.revoked_at = datetime.now(timezone.utc); db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/api", secure=settings.AUTH_COOKIE_SECURE, httponly=True, samesite="strict")
    response.delete_cookie(CSRF_COOKIE, path="/api", secure=settings.AUTH_COOKIE_SECURE, samesite="strict")
    return {"ok": True}

@router.get("/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    memberships = db.scalars(select(ProjectMembership).where(ProjectMembership.user_id == user.id)).all()
    projects = []
    for membership in memberships:
        project = db.get(Project, membership.project_id)
        if project: projects.append({"project_id": str(project.id), "project_name": project.name,
            "role": membership.role, "permissions": project_permissions(membership.role)})
    return {"user": _public_user(user), "permissions": project_permissions(None, user.global_role == "administrator"),
            "projects": projects}

@router.get("/users")
def list_users(_admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    return [_public_user(u) for u in db.scalars(select(User).order_by(User.email)).all()]

@router.get("/projects/{project_id}/memberships")
def list_memberships(project_id: UUID, _admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    if not db.get(Project, project_id): raise HTTPException(404, "Project not found")
    rows = db.scalars(select(ProjectMembership).where(ProjectMembership.project_id == project_id)
                      .order_by(ProjectMembership.created_at)).all()
    result = []
    for row in rows:
        user = db.get(User, row.user_id)
        if user:
            result.append({"project_id": str(project_id), "user_id": str(user.id), "email": user.email,
                           "is_active": user.is_active, "role": row.role, "permissions": project_permissions(row.role)})
    return result

@router.post("/users", status_code=201, dependencies=[Depends(_csrf)])
def create_user(payload: CreateUserBody, _admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    if payload.global_role not in {"user", "administrator"}: raise HTTPException(422, "Invalid global role")
    email = payload.email.lower().strip()
    if db.scalar(select(User.id).where(func.lower(User.email) == email)): raise HTTPException(409, "User already exists")
    user = User(email=email, password_hash=hash_password(payload.password), global_role=payload.global_role, is_active=False)
    db.add(user); db.commit(); db.refresh(user); return _public_user(user)

@router.patch("/users/{user_id}/activation", dependencies=[Depends(_csrf)])
def set_activation(user_id: UUID, payload: ActiveBody, _admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    user = db.get(User, user_id)
    if not user: raise HTTPException(404, "User not found")
    if not payload.is_active and user.global_role == "administrator" and user.is_active:
        count = db.scalar(select(func.count()).select_from(User).where(User.global_role == "administrator", User.is_active.is_(True))) or 0
        if count <= 1: raise HTTPException(409, "Cannot deactivate the last active administrator")
    user.is_active = payload.is_active
    if not user.is_active:
        db.query(UserSession).filter(UserSession.user_id == user.id, UserSession.revoked_at.is_(None)).update(
            {UserSession.revoked_at: datetime.now(timezone.utc)}, synchronize_session=False)
    db.commit(); return _public_user(user)

@router.put("/projects/{project_id}/memberships/{user_id}")
def set_membership(project_id: UUID, user_id: UUID, payload: MembershipBody, request: Request,
    actor: User = Depends(require_admin), session: UserSession = Depends(get_current_session), db: Session = Depends(get_db)):
    verify_csrf(request, session)
    if payload.role not in {"project_manager", "reviewer", "viewer"}: raise HTTPException(422, "Invalid project role")
    project, user = db.get(Project, project_id), db.get(User, user_id)
    if not project or not user: raise HTTPException(404, "Project or user not found")
    row = db.scalar(select(ProjectMembership).where(ProjectMembership.project_id == project_id, ProjectMembership.user_id == user_id))
    if row is None:
        row = ProjectMembership(project_id=project_id, user_id=user_id, role=payload.role, created_by_user_id=actor.id); db.add(row)
    else: row.role = payload.role
    db.commit(); return {"project_id": str(project_id), "user_id": str(user_id), "role": row.role,
                         "permissions": project_permissions(row.role)}

@router.delete("/projects/{project_id}/memberships/{user_id}", status_code=204)
def delete_membership(project_id: UUID, user_id: UUID, request: Request,
    _actor: User = Depends(require_admin), session: UserSession = Depends(get_current_session), db: Session = Depends(get_db)):
    verify_csrf(request, session)
    row = db.scalar(select(ProjectMembership).where(ProjectMembership.project_id == project_id, ProjectMembership.user_id == user_id))
    if row: db.delete(row); db.commit()
    return Response(status_code=204)
