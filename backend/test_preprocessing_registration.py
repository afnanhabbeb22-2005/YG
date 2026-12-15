
from uuid import UUID
from pprint import pprint

from app.database.connection import SessionLocal

from app.services.preprocessing.preprocessing_service import (
    preprocessing_service
)


PAGE_ID = UUID(
    "63c42689-821f-414f-868b-d9678e1b409f"
)


def main():

    with SessionLocal() as db:

        result = preprocessing_service.preprocess_page(
            db=db,
            page_id=PAGE_ID
        )

        print("Preprocessing registration successful")

        print("\nPage ID:", result["page_id"])

        print("Status:", result["status"])

        print("Message:", result["message"])

        print(
            "Default processed image:",
            result["processed_image_path"]
        )

        print(
            "Total variants:",
            result["total_variants"]
        )

        print("\nRegistered image variants:")

        pprint(result["variants"])


if __name__ == "__main__":
    main()
