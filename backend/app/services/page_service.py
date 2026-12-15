
import logging
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import Document, DocumentPage
from app.services.storage import storage_service


logger = logging.getLogger(__name__)


class PageService:

    def register_pages(
        self,
        db: Session,
        document_id: UUID,
        pages: list[dict]
    ):

        try:
            document = db.scalar(
                select(Document)
                .where(Document.id == document_id)
                .with_for_update()
            )

            if document is None:
                raise ValueError("Document not found")

            if not pages:
                raise ValueError("No rendered pages provided")

            # Validate page numbering
            page_numbers = [
                page["page_number"] for page in pages
            ]

            if sorted(page_numbers) != list(
                range(1, len(pages) + 1)
            ):
                raise ValueError("Invalid page numbering")

            # Check existing page records
            existing_pages = db.scalars(
                select(DocumentPage)
                .where(
                    DocumentPage.document_id == document_id
                )
                .order_by(DocumentPage.page_number)
            ).all()

            if existing_pages:

                existing_mapping = {
                    page.page_number: page.image_path
                    for page in existing_pages
                }

                incoming_mapping = {
                    page["page_number"]: page["image_path"]
                    for page in pages
                }

                if existing_mapping != incoming_mapping:
                    raise ValueError(
                        "Existing page records do not match"
                    )

                for page in existing_pages:
                    storage_service.get_file_path(
                        page.image_path
                    )

                db.commit()
                return existing_pages

            registered_pages = []

            for page in pages:

                # Ensure the rendered image exists
                storage_service.get_file_path(
                    page["image_path"]
                )

                document_page = DocumentPage(
                    document_id=document_id,
                    page_number=page["page_number"],
                    image_path=page["image_path"],
                    status="pending"
                )

                db.add(document_page)
                registered_pages.append(document_page)

            # Update parent document
            document.total_pages = len(registered_pages)
            document.status = "rendered"

            db.commit()

            logger.info(
                "Registered %s pages for document %s",
                len(registered_pages),
                document_id
            )

            return registered_pages

        except Exception:

            db.rollback()

            logger.exception(
                "Failed to register document pages"
            )

            raise


page_service = PageService()
