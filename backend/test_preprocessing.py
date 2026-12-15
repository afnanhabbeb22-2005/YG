
from uuid import UUID
from pprint import pprint
from time import perf_counter

from app.database.connection import SessionLocal
from app.database.models import DocumentPage

from app.services.preprocessing.image_processor import (
    image_processor
)


PAGE_ID = UUID(
    "63c42689-821f-414f-868b-d9678e1b409f"
)


def main():

    with SessionLocal() as db:

        page = db.get(DocumentPage, PAGE_ID)

        if page is None:
            raise ValueError("Page not found")

        print("Page found successfully")
        print("Page ID:", page.id)
        print("Image path:", page.image_path)

        print("\nStarting image preprocessing...\n")

        start_time = perf_counter()

        result = image_processor.process_page(
            page_id=page.id,
            image_path=page.image_path
        )

        elapsed_time = perf_counter() - start_time

        print("Image preprocessing completed successfully")

        print("Image width:", result["width"])
        print("Image height:", result["height"])

        print(
            "Total variants generated:",
            len(result["variants"])
        )

        print(
            "Processing time:",
            round(elapsed_time, 2),
            "seconds"
        )

        print("\nGenerated image variants:\n")

        pprint(result["variants"])


if __name__ == "__main__":
    main()
