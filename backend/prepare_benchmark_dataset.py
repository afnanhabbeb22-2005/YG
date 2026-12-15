
import json
import hashlib

from pathlib import Path

from PIL import Image


PROJECT_ROOT = Path(__file__).resolve().parent.parent

DATASET_DIR = (
    PROJECT_ROOT /
    "datasets" /
    "historical_benchmark"
)

IMAGE_DIR = DATASET_DIR / "images"

GROUND_TRUTH_DIR = DATASET_DIR / "ground_truth"

METADATA_DIR = DATASET_DIR / "metadata"

RESULTS_DIR = DATASET_DIR / "results"

REPORTS_DIR = DATASET_DIR / "reports"


DOCUMENTS = [
    {
        "document_id": "FRA_001",
        "language": "fra",
        "document_type": "printed",
        "quality": "clean"
    },
    {
        "document_id": "FRA_002",
        "language": "fra",
        "document_type": "handwritten",
        "quality": "clear"
    },
    {
        "document_id": "FRA_003",
        "language": "fra",
        "document_type": "mixed",
        "quality": "standard"
    },
    {
        "document_id": "FRA_004",
        "language": "fra",
        "document_type": "mixed",
        "quality": "degraded",
        "year": 1841,
        "description": "Historical marriage register"
    },
    {
        "document_id": "SPA_001",
        "language": "spa",
        "document_type": "handwritten",
        "quality": "clear"
    },
    {
        "document_id": "SPA_002",
        "language": "spa",
        "document_type": "printed",
        "quality": "clean"
    }
]


def sha256_file(path):

    digest = hashlib.sha256()

    with path.open("rb") as file:

        for block in iter(
            lambda: file.read(65536), b""
        ):
            digest.update(block)

    return digest.hexdigest()


def main():

    for directory in [
        IMAGE_DIR,
        GROUND_TRUTH_DIR,
        METADATA_DIR,
        RESULTS_DIR,
        REPORTS_DIR
    ]:

        directory.mkdir(
            parents=True,
            exist_ok=True
        )

    records = []

    print("=" * 65)
    print("HISTORICAL DOCUMENT BENCHMARK DATASET")
    print("=" * 65)

    for document in DOCUMENTS:

        record = document.copy()

        document_id = record["document_id"]

        image_path = IMAGE_DIR / f"{document_id}.png"

        truth_path = (
            GROUND_TRUTH_DIR /
            f"{document_id}.txt"
        )

        record["image_file"] = image_path.name

        record["ground_truth_file"] = truth_path.name

        record["image_available"] = image_path.is_file()

        record["ground_truth_available"] = (
            truth_path.is_file()
            and bool(
                truth_path.read_text(
                    encoding="utf-8"
                ).strip()
            )
        )

        if image_path.is_file():

            with Image.open(image_path) as image:

                record["width"] = image.width
                record["height"] = image.height

            record["sha256"] = sha256_file(
                image_path
            )

            print(
                f"{document_id}: AVAILABLE | "
                f'{record["width"]}x{record["height"]}'
            )

        else:

            print(f"{document_id}: IMAGE PENDING")

        records.append(record)

    manifest = {
        "dataset_name": "Historical Document Benchmark",
        "dataset_version": "1.0",

        "total_documents": len(records),

        "available_images": sum(
            item["image_available"]
            for item in records
        ),

        "available_ground_truth": sum(
            item["ground_truth_available"]
            for item in records
        ),

        "documents": records
    }

    output_path = METADATA_DIR / "dataset_manifest.json"

    output_path.write_text(
        json.dumps(
            manifest,
            indent=4,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    print("\n" + "=" * 65)
    print("DATASET PREPARATION COMPLETED")
    print("=" * 65)

    print("Registered documents:", len(records))

    print(
        "Available images:",
        manifest["available_images"]
    )

    print(
        "Available ground truth:",
        manifest["available_ground_truth"]
    )

    print("Manifest:", output_path)


if __name__ == "__main__":
    main()
