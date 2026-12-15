
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import select

from app.database.connection import get_db
from app.database.models import Project, ProjectMembership, User
from app.services.auth import get_current_user
from app.schemas.project import (
    ProjectCreate,
    ProjectUpdate,
    ProjectResponse
)


router = APIRouter(
    prefix="/api/projects",
    tags=["Projects"]
)


# Create a new project
@router.post(
    "",
    response_model=ProjectResponse,
    status_code=201
)
def create_project(
    payload: ProjectCreate,
    db: Session = Depends(get_db)
):
    project = Project(**payload.model_dump())

    db.add(project)
    db.commit()
    db.refresh(project)

    return project


# Retrieve all projects
@router.get(
    "",
    response_model=list[ProjectResponse]
)
def get_projects(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    statement = select(Project).order_by(
        Project.created_at.desc()
    )
    if user.global_role != "administrator":
        statement = statement.join(ProjectMembership, ProjectMembership.project_id == Project.id).where(ProjectMembership.user_id == user.id)

    projects = db.scalars(statement).all()

    return projects


# Retrieve a specific project
@router.get(
    "/{project_id}",
    response_model=ProjectResponse
)
def get_project(
    project_id: UUID,
    db: Session = Depends(get_db)
):
    project = db.get(Project, project_id)

    if project is None:
        raise HTTPException(
            status_code=404,
            detail="Project not found"
        )

    return project


# Update an existing project
@router.patch(
    "/{project_id}",
    response_model=ProjectResponse
)
def update_project(
    project_id: UUID,
    payload: ProjectUpdate,
    db: Session = Depends(get_db)
):
    project = db.get(Project, project_id)

    if project is None:
        raise HTTPException(
            status_code=404,
            detail="Project not found"
        )

    update_data = payload.model_dump(
        exclude_unset=True
    )

    for field in ("name", "languages"):
        if field in update_data and update_data[field] is None:
            raise HTTPException(
                status_code=422,
                detail=f"{field} cannot be null"
            )

    for key, value in update_data.items():
        setattr(project, key, value)

    db.commit()
    db.refresh(project)

    return project
