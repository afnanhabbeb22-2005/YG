
import logging
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import DocumentPage
from app.services.storage import storage_service

from app.services.preprocessing.image_processor import (
    image_processor
)


logger = logging.getLogger(__name__)


class PreprocessingService:

    VARIANT_NAMES = [
        "grayscale",
        "denoised",
        "background_corrected",
        "enhanced",
        "sharpened",
        "sauvola",
        "otsu"
    ]

    def preprocess_page(
        self,
        db: Session,
        page_id: UUID
    ):

        try:

            page = db.scalar(
                select(DocumentPage)
                .where(DocumentPage.id == page_id)
                .with_for_update()
            )

            if page is None:
                raise ValueError("Page not found")

            storage_service.get_file_path(
                page.image_path
            )

            output_directory = (
                storage_service.root /
                "processed" /
                str(page_id)
            )

            # Check previously generated images
            existing_variants = {}

            for name in self.VARIANT_NAMES:

                image_path = (
                    output_directory / f"{name}.png"
                )

                if image_path.is_file():

                    existing_variants[name] = (
                        image_path.relative_to(
                            storage_service.root
                        ).as_posix()
                    )

            # Reuse previously generated images
            if len(existing_variants) == len(
                self.VARIANT_NAMES
            ):

                variants = existing_variants

                message = (
                    "Existing processed images registered"
                )

            else:

                result = image_processor.process_page(
                    page_id=page.id,
                    image_path=page.image_path
                )

                variants = result["variants"]

                message = (
                    "Image preprocessing completed"
                )

            # Set provisional default OCR image
            page.processed_image_path = variants["enhanced"]

            # Avoid resetting later processing stages
            if page.status in ("pending", "preprocessed"):
                page.status = "preprocessed"

            db.commit()
            db.refresh(page)

            return {
                "page_id": str(page.id),
                "status": page.status,
                "message": message,
                "processed_image_path": (
                    page.processed_image_path
                ),
                "total_variants": len(variants),
                "variants": variants
            }

        except Exception:

            db.rollback()

            logger.exception(
                "Image preprocessing registration failed"
            )

            raise


preprocessing_service = PreprocessingService()
