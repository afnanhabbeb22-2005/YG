
from uuid import UUID
from pprint import pprint
from time import perf_counter

from app.database.connection import SessionLocal
from app.database.models import DocumentPage

from app.services.preprocessing.document_cropper import (
    document_cropper
)


PAGE_ID = UUID(
    "63c42689-821f-414f-868b-d9678e1b409f"
)


def main():

    with SessionLocal() as db:

        page = db.get(DocumentPage, PAGE_ID)

        if page is None:
            raise ValueError("Document page not found")

        print("Page found successfully")
        print("Page ID:", page.id)
        print("Original image:", page.image_path)

        print("\nStarting document cropping...\n")

        start_time = perf_counter()

        result = document_cropper.crop_page(
            page_id=page.id,
            image_path=page.image_path
        )

        elapsed_time = perf_counter() - start_time

        print("Document cropping completed successfully")

        print(
            "Original dimensions:",
            result["original_width"],
            "x",
            result["original_height"]
        )

        print(
            "Total regions detected:",
            result["total_regions"]
        )

        print(
            "Fallback used:",
            result["fallback_used"]
        )

        print(
            "Processing time:",
            round(elapsed_time, 2),
            "seconds"
        )

        print(
            "\nPreview image:",
            result["preview_path"]
        )

        print("\nDetected regions:\n")

        pprint(result["regions"])


if __name__ == "__main__":
    main()
