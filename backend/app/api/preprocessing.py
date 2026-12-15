
import logging
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse

from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.database.models import DocumentPage

from app.schemas.preprocessing import PreprocessingResponse

from app.services.preprocessing.preprocessing_service import (
    preprocessing_service
)

from app.services.storage import storage_service


logger = logging.getLogger(__name__)


router = APIRouter(
    prefix="/api/pages",
    tags=["Image Preprocessing"]
)


# Preprocess a document page
@router.post(
    "/{page_id}/preprocess",
    response_model=PreprocessingResponse
)
def preprocess_page(
    page_id: UUID,
    profile: str | None = Query(default=None),
    db: Session = Depends(get_db),
):

    page = db.get(DocumentPage, page_id)

    if page is None:
        raise HTTPException(
            status_code=404,
            detail="Page not found"
        )

    try:

        return preprocessing_service.preprocess_page(
            db=db,
            page_id=page_id,
            profile=profile,
        )

    except HTTPException:
        raise

    except Exception:

        logger.exception(
            "Page preprocessing failed"
        )

        raise HTTPException(
            status_code=500,
            detail="Image preprocessing failed"
        )


# Retrieve available image variants
@router.get("/{page_id}/variants")
def get_image_variants(
    page_id: UUID,
    db: Session = Depends(get_db)
):

    page = db.get(DocumentPage, page_id)

    if page is None:
        raise HTTPException(
            status_code=404,
            detail="Page not found"
        )

    variants = {}

    for name in preprocessing_service.VARIANT_NAMES:

        relative_path = (
            f"processed/{page_id}/{name}.png"
        )

        full_path = (
            storage_service.root / relative_path
        )

        if full_path.is_file():

            variants[name] = {
                "name": name,
                "image_url": (
                    f"/api/pages/{page_id}"
                    f"/variants/{name}"
                )
            }

    return {
        "page_id": str(page_id),
        "status": page.status,
        "total_variants": len(variants),
        "variants": variants
    }


# Display a specific processed image
@router.get("/{page_id}/variants/{variant_name}")
def get_processed_image(
    page_id: UUID,
    variant_name: str,
    db: Session = Depends(get_db)
):

    page = db.get(DocumentPage, page_id)

    if page is None:
        raise HTTPException(
            status_code=404,
            detail="Page not found"
        )

    if variant_name not in (
        preprocessing_service.VARIANT_NAMES
    ):

        raise HTTPException(
            status_code=400,
            detail="Invalid image variant"
        )

    relative_path = (
        f"processed/{page_id}/{variant_name}.png"
    )

    image_path = storage_service.get_file_path(
        relative_path
    )

    return FileResponse(
        path=image_path,
        media_type="image/png"
    )
