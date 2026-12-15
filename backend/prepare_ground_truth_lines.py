
import json
import math

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


PROJECT_ROOT = Path(__file__).resolve().parent.parent

DATASET_DIR = (
    PROJECT_ROOT /
    "datasets" /
    "historical_benchmark"
)

DOCUMENT_ID = "FRA_002"

IMAGE_PATH = (
    DATASET_DIR /
    "images" /
    f"{DOCUMENT_ID}.png"
)

METADATA_PATH = (
    DATASET_DIR /
    "metadata" /
    f"{DOCUMENT_ID}.json"
)

OUTPUT_DIR = (
    DATASET_DIR /
    "line_samples" /
    DOCUMENT_ID
)


def main():

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    image = Image.open(
        IMAGE_PATH
    ).convert("RGB")

    metadata = json.loads(
        METADATA_PATH.read_text(
            encoding="utf-8"
        )
    )

    lines = metadata["lines"]

    annotation_size = metadata["annotation_size"]

    if annotation_size is None:
        raise ValueError("Missing annotation dimensions")

    annotation_width = int(
        annotation_size["width"]
    )

    annotation_height = int(
        annotation_size["height"]
    )

    if image.size != (
        annotation_width,
        annotation_height
    ):
        raise ValueError(
            "Image and annotation dimensions do not match"
        )

    preview = image.copy()

    draw = ImageDraw.Draw(preview)

    font = ImageFont.truetype(
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        30
    )

    results = []
    failures = []

    print("=" * 70)
    print("HISTORICAL GROUND-TRUTH LINE EXTRACTION")
    print("=" * 70)

    print("Document:", DOCUMENT_ID)
    print("Image dimensions:", image.size)
    print("Annotated lines:", len(lines))

    for line in lines:

        number = line["line_number"]

        try:

            x = float(line["hpos"])
            y = float(line["vpos"])
            width = float(line["width"])
            height = float(line["height"])

            if width <= 0 or height <= 0:
                raise ValueError("Invalid line dimensions")

            if (
                x < 0 or y < 0
                or x + width > image.width
                or y + height > image.height
            ):
                raise ValueError(
                    "Annotation outside image boundaries"
                )

            x1 = math.floor(x)
            y1 = math.floor(y)
            x2 = math.ceil(x + width)
            y2 = math.ceil(y + height)

            bbox = (x1, y1, x2, y2)

            crop = image.crop(bbox)

            line_id = f"line_{number:03d}"

            image_name = f"{line_id}.png"
            text_name = f"{line_id}.gt.txt"

            crop.save(
                OUTPUT_DIR / image_name
            )

            (OUTPUT_DIR / text_name).write_text(
                line["text"],
                encoding="utf-8"
            )

            draw.rectangle(
                bbox,
                outline=(0, 180, 0),
                width=4
            )

            draw.text(
                (max(0, x1 - 65), y1),
                str(number),
                font=font,
                fill=(220, 0, 0)
            )

            results.append({
                "line_number": number,
                "annotation_id": line["line_id"],
                "image": image_name,
                "ground_truth_file": text_name,
                "ground_truth": line["text"],
                "bbox": list(bbox),
                "width": crop.width,
                "height": crop.height,
                "alignment_verified": False
            })

            print(
                f"[{number:03d}] "
                f"{crop.width}x{crop.height} | "
                f'{line["text"]}'
            )

        except Exception as error:

            failures.append({
                "line_number": number,
                "error": str(error)
            })

            print(
                f"Line {number:03d} failed:",
                error
            )

    preview.thumbnail(
        (2400, 2400),
        Image.Resampling.LANCZOS
    )

    preview.save(
        OUTPUT_DIR / "alignment_preview.png"
    )

    summary = {
        "document_id": DOCUMENT_ID,

        "source_image_size": list(image.size),

        "annotated_lines": len(lines),

        "extracted_lines": len(results),

        "failed_lines": failures,

        "reference_characters": sum(
            len(item["ground_truth"])
            for item in results
        ),

        "reference_words": sum(
            len(item["ground_truth"].split())
            for item in results
        ),

        "alignment_verified": False,

        "training_overlap_verified": False,

        "lines": results
    }

    (OUTPUT_DIR / "line_manifest.json").write_text(
        json.dumps(
            summary,
            indent=4,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    print("\n" + "=" * 70)
    print("GROUND-TRUTH LINE EXTRACTION COMPLETED")
    print("=" * 70)

    print("Annotated lines:", len(lines))
    print("Extracted lines:", len(results))
    print("Failed lines:", len(failures))

    print(
        "Reference characters:",
        summary["reference_characters"]
    )

    print(
        "Reference words:",
        summary["reference_words"]
    )

    print("Visual alignment verified: False")

    print("Output directory:", OUTPUT_DIR)


if __name__ == "__main__":
    main()
