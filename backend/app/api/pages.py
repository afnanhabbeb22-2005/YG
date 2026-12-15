
import logging
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.database.models import Document, DocumentPage

from app.schemas.document import (
    DocumentPageResponse,
    RenderDocumentResponse
)

from app.services.document_renderer import document_renderer
from app.services.page_service import page_service
from app.services.storage import storage_service


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api",
    tags=["Document Pages"]
)


# Render an uploaded document
@router.post(
    "/documents/{document_id}/render",
    response_model=RenderDocumentResponse
)
def render_document(
    document_id: UUID,
    db: Session = Depends(get_db)
):

    document = db.scalar(
        select(Document)
        .where(Document.id == document_id)
        .with_for_update()
    )

    if document is None:
        raise HTTPException(
            status_code=404,
            detail="Document not found"
        )

    # Check whether pages already exist
    existing_pages = db.scalars(
        select(DocumentPage)
        .where(
            DocumentPage.document_id == document_id
        )
        .order_by(DocumentPage.page_number)
    ).all()

    if existing_pages:

        for page in existing_pages:
            storage_service.get_file_path(page.image_path)

        return {
            "document_id": document_id,
            "total_pages": len(existing_pages),
            "status": document.status,
            "message": "Document already rendered",
            "pages": existing_pages
        }

    try:

        pages = document_renderer.render_document(
            document_id=document.id,
            storage_path=document.storage_path
        )

        registered_pages = page_service.register_pages(
            db=db,
            document_id=document.id,
            pages=pages
        )

        return {
            "document_id": document_id,
            "total_pages": len(registered_pages),
            "status": "rendered",
            "message": "Document rendered successfully",
            "pages": registered_pages
        }

    except FileExistsError:

        db.rollback()

        raise HTTPException(
            status_code=409,
            detail=(
                "Rendered files already exist without "
                "registered database pages. "
                "Recovery is required."
            )
        )

    except ValueError as error:

        db.rollback()

        raise HTTPException(
            status_code=422,
            detail=str(error)
        )

    except Exception:

        db.rollback()

        logger.exception("Document rendering failed")

        raise HTTPException(
            status_code=500,
            detail="Document rendering failed"
        )


# Retrieve all pages of a document
@router.get(
    "/documents/{document_id}/pages",
    response_model=list[DocumentPageResponse]
)
def get_document_pages(
    document_id: UUID,
    db: Session = Depends(get_db)
):

    document = db.get(Document, document_id)

    if document is None:
        raise HTTPException(
            status_code=404,
            detail="Document not found"
        )

    statement = (
        select(DocumentPage)
        .where(
            DocumentPage.document_id == document_id
        )
        .order_by(DocumentPage.page_number)
    )

    return db.scalars(statement).all()


# Retrieve individual page details
@router.get(
    "/pages/{page_id}",
    response_model=DocumentPageResponse
)
def get_page(
    page_id: UUID,
    db: Session = Depends(get_db)
):

    page = db.get(DocumentPage, page_id)

    if page is None:
        raise HTTPException(
            status_code=404,
            detail="Page not found"
        )

    return page


# Display rendered page image
@router.get("/pages/{page_id}/image")
def get_page_image(
    page_id: UUID,
    db: Session = Depends(get_db)
):

    page = db.get(DocumentPage, page_id)

    if page is None:
        raise HTTPException(
            status_code=404,
            detail="Page not found"
        )

    image_path = storage_service.get_file_path(
        page.image_path
    )

    return FileResponse(
        path=image_path,
        media_type="image/png"
    )


@router.post("/pages/{page_id}/quality", summary="Assess a historical document page")
def assess_page_quality(page_id: UUID, db: Session = Depends(get_db)):
    page = db.get(DocumentPage, page_id)
    if page is None:
        raise HTTPException(404, "Page not found")
    from datetime import datetime, timezone
    from app.services.quality_assessment import quality_assessment
    assessment = quality_assessment.assess_relative(page.image_path)
    page.quality_assessment = assessment
    page.quality_assessed_at = datetime.now(timezone.utc)
    if page.preprocessing_profile is None:
        page.preprocessing_profile = assessment["recommended_profile"]
    db.commit()
    db.refresh(page)
    return {
        "page_id": str(page.id),
        "quality_assessment": page.quality_assessment,
        "recommended_profile": assessment["recommended_profile"],
        "preprocessing_profile": page.preprocessing_profile,
    }


@router.get("/pages/{page_id}/quality", summary="Read persisted page quality assessment")
def get_page_quality(page_id: UUID, db: Session = Depends(get_db)):
    page = db.get(DocumentPage, page_id)
    if page is None:
        raise HTTPException(404, "Page not found")
    if page.quality_assessment is None:
        raise HTTPException(404, "Page has not been assessed")
    return {
        "page_id": str(page.id),
        "quality_assessment": page.quality_assessment,
        "preprocessing_profile": page.preprocessing_profile,
        "quality_assessed_at": page.quality_assessed_at,
    }
