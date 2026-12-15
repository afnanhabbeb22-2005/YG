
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
        page_id: UUID,
        profile: str | None = None,
    ):

        try:

            page = db.scalar(
                select(DocumentPage)
                .where(DocumentPage.id == page_id)
                .with_for_update()
            )

            if page is None:
                raise ValueError("Page not found")

            previous_profile = page.preprocessing_profile
            allowed_profiles = {
                "clean_print", "degraded_print", "historical_handwritten",
                "low_contrast", "uneven_illumination", "structured_register",
            }
            if profile is not None:
                if profile not in allowed_profiles:
                    raise ValueError("Unsupported preprocessing profile")
                page.preprocessing_profile = profile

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
            profile_changed = profile is not None and previous_profile != profile
            if len(existing_variants) == len(
                self.VARIANT_NAMES
            ) and not profile_changed:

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

            # Choose a conservative OCR candidate from an explicit profile.
            profile_image = {
                "clean_print": "enhanced",
                "degraded_print": "sauvola",
                "historical_handwritten": "sharpened",
                "low_contrast": "enhanced",
                "uneven_illumination": "background_corrected",
                "structured_register": "sauvola",
            }.get(page.preprocessing_profile or "clean_print", "enhanced")
            page.processed_image_path = variants.get(profile_image, variants["enhanced"])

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
