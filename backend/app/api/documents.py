
import logging
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    UploadFile,
    File,
    Form
)

from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.database.models import Project, Document, ProjectMembership, User
from app.services.auth import get_current_user
from app.schemas.document import DocumentResponse
from app.services.storage import storage_service


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/documents",
    tags=["Documents"]
)


# Upload a historical document
@router.post(
    "/upload",
    response_model=DocumentResponse,
    status_code=201
)
async def upload_document(
    project_id: UUID = Form(...),
    file: UploadFile = File(...),
    db: Session = Depends(get_db)
):

    project = db.get(Project, project_id)

    if project is None:
        await file.close()

        raise HTTPException(
            status_code=404,
            detail="Project not found"
        )

    # Validate and save the uploaded file
    file_info = await storage_service.save_document(
        file=file,
        project_id=project_id
    )

    try:

        document = Document(
            id=file_info["document_id"],
            project_id=project_id,
            original_filename=file_info["original_filename"],
            storage_path=file_info["storage_path"],
            file_type=file_info["file_type"],
            file_size=file_info["file_size"],
            total_pages=0,
            status="uploaded"
        )

        db.add(document)
        db.commit()

    except Exception:

        db.rollback()

        logger.exception(
            "Failed to save document metadata"
        )

        # Remove uploaded file if database insertion fails
        try:
            storage_service.get_file_path(
                file_info["storage_path"]
            ).unlink(missing_ok=True)

        except Exception:
            logger.exception(
                "Failed to clean up uploaded file"
            )

        raise HTTPException(
            status_code=500,
            detail="Failed to save document metadata"
        )

    db.refresh(document)

    return document


# Retrieve documents
@router.get(
    "",
    response_model=list[DocumentResponse]
)
def get_documents(
    project_id: UUID | None = None,
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
):

    statement = select(Document)

    if project_id is not None:

        statement = statement.where(
            Document.project_id == project_id
        )
    if user.global_role != "administrator":
        statement = statement.join(ProjectMembership, ProjectMembership.project_id == Document.project_id).where(ProjectMembership.user_id == user.id)

    statement = statement.order_by(
        Document.created_at.desc()
    )

    return db.scalars(statement).all()


# Retrieve a specific document
@router.get(
    "/{document_id}",
    response_model=DocumentResponse
)
def get_document(
    document_id: UUID,
    db: Session = Depends(get_db)
):

    document = db.get(Document, document_id)

    if document is None:

        raise HTTPException(
            status_code=404,
            detail="Document not found"
        )

    return document


# Download the original document
@router.get("/{document_id}/download")
def download_document(
    document_id: UUID,
    db: Session = Depends(get_db)
):

    document = db.get(Document, document_id)

    if document is None:

        raise HTTPException(
            status_code=404,
            detail="Document not found"
        )

    file_path = storage_service.get_file_path(
        document.storage_path
    )

    return FileResponse(
        path=file_path,
        filename=document.original_filename,
        media_type="application/octet-stream"
    )
