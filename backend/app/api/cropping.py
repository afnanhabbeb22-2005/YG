
import json
import logging
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    HTTPException
)

from fastapi.responses import FileResponse

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.database.models import DocumentPage

from app.schemas.cropping import CroppingResponse

from app.services.preprocessing.document_cropper import (
    document_cropper
)

from app.services.storage import storage_service


logger = logging.getLogger(__name__)


router = APIRouter(
    prefix="/api/pages",
    tags=["Document Cropping"]
)


def load_region_metadata(page_id: UUID):

    relative_path = (
        f"cropped/{page_id}/regions.json"
    )

    metadata_path = storage_service.get_file_path(
        relative_path
    )

    with metadata_path.open(
        "r",
        encoding="utf-8"
    ) as file:

        metadata = json.load(file)

    metadata["metadata_path"] = relative_path

    return CroppingResponse.model_validate(metadata)


# Automatically crop a document page
@router.post(
    "/{page_id}/crop",
    response_model=CroppingResponse
)
def crop_page(
    page_id: UUID,
    db: Session = Depends(get_db)
):

    page = db.scalar(
        select(DocumentPage)
        .where(DocumentPage.id == page_id)
        .with_for_update()
    )

    if page is None:

        raise HTTPException(
            status_code=404,
            detail="Page not found"
        )

    try:

        result = document_cropper.crop_page(
            page_id=page.id,
            image_path=page.image_path
        )

        response = CroppingResponse.model_validate(
            result
        )

        db.commit()

        return response

    except HTTPException:

        db.rollback()
        raise

    except Exception:

        db.rollback()

        logger.exception(
            "Document cropping failed"
        )

        raise HTTPException(
            status_code=500,
            detail="Document cropping failed"
        )


# Retrieve saved region metadata
@router.get(
    "/{page_id}/regions",
    response_model=CroppingResponse
)
def get_page_regions(
    page_id: UUID,
    db: Session = Depends(get_db)
):

    page = db.get(DocumentPage, page_id)

    if page is None:

        raise HTTPException(
            status_code=404,
            detail="Page not found"
        )

    return load_region_metadata(page_id)


# Display the detected regions preview
@router.get("/{page_id}/crop-preview")
def get_crop_preview(
    page_id: UUID,
    db: Session = Depends(get_db)
):

    page = db.get(DocumentPage, page_id)

    if page is None:

        raise HTTPException(
            status_code=404,
            detail="Page not found"
        )

    metadata = load_region_metadata(page_id)

    image_path = storage_service.get_file_path(
        metadata.preview_path
    )

    return FileResponse(
        path=image_path,
        media_type="image/png"
    )


# Display a specific cropped region
@router.get("/{page_id}/regions/{region_number}/image")
def get_region_image(
    page_id: UUID,
    region_number: int,
    db: Session = Depends(get_db)
):

    page = db.get(DocumentPage, page_id)

    if page is None:

        raise HTTPException(
            status_code=404,
            detail="Page not found"
        )

    metadata = load_region_metadata(page_id)

    for region in metadata.regions:

        if region.region_number == region_number:

            image_path = storage_service.get_file_path(
                region.image_path
            )

            return FileResponse(
                path=image_path,
                media_type="image/png"
            )

    raise HTTPException(
        status_code=404,
        detail="Region not found"
    )
