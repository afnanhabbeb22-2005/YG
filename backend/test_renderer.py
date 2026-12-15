
from uuid import UUID
from pprint import pprint

from app.database.connection import SessionLocal
from app.database.models import Document
from app.services.document_renderer import document_renderer


DOCUMENT_ID = UUID(
    "c257ce5b-35c5-4d00-b35b-417093454ab6"
)


def test_rendering():

    with SessionLocal() as db:

        document = db.get(Document, DOCUMENT_ID)

        if document is None:
            print("Document not found")
            return

        print("Document found successfully")
        print("Filename:", document.original_filename)
        print("Storage path:", document.storage_path)

        print("\nStarting document rendering...\n")

        pages = document_renderer.render_document(
            document_id=document.id,
            storage_path=document.storage_path
        )

        print("Rendering completed successfully")
        print("Total pages extracted:", len(pages))

        print("\nPage information:")
        pprint(pages)


if __name__ == "__main__":
    test_rendering()
