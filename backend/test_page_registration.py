
from uuid import UUID

from app.database.connection import SessionLocal
from app.database.models import Document
from app.services.page_service import page_service


DOCUMENT_ID = UUID(
    "c257ce5b-35c5-4d00-b35b-417093454ab6"
)


def main():

    pages = [
        {
            "page_number": 1,
            "image_path": (
                f"pages/{DOCUMENT_ID}/page_0001.png"
            ),
            "width": 4000,
            "height": 1800
        }
    ]

    with SessionLocal() as db:

        registered_pages = page_service.register_pages(
            db=db,
            document_id=DOCUMENT_ID,
            pages=pages
        )

        print("Page registration successful")
        print("Registered pages:", len(registered_pages))

        for page in registered_pages:

            print("\nPage ID:", page.id)
            print("Page number:", page.page_number)
            print("Image path:", page.image_path)
            print("Page status:", page.status)

        document = db.get(Document, DOCUMENT_ID)

        print("\nDocument information:")
        print("Total pages:", document.total_pages)
        print("Document status:", document.status)


if __name__ == "__main__":
    main()
