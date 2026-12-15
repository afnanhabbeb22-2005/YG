
import json
import hashlib
import random

from collections import defaultdict
from pathlib import Path
from statistics import mean, median

from PIL import Image, ImageDraw, ImageFont, ImageOps

import benchmark_tesseract_printed as engine


PROJECT_ROOT = Path(__file__).resolve().parent.parent

ROOT = (
    PROJECT_ROOT /
    "datasets" /
    "historical_benchmark" /
    "independent_validation"
)

DATASET_ID = "FRA_VAL_002"

SOURCE_DIR = ROOT / "sources" / "ocr17" / "XIX"

OUTPUT_DIR = ROOT / "metadata" / DATASET_ID

SOURCE_REPOSITORY = (
    "https://github.com/e-ditiones/OCR17"
)

SOURCE_COMMIT = (
    "98133010d957cfaa1eeadb28be9da6f37e96c9f2"
)

CONTACT_SHEET_SAMPLES = 20


def sha256_file(path):
    return hashlib.sha256(
        path.read_bytes()
    ).hexdigest()


def relative_path(path):
    return path.relative_to(
        PROJECT_ROOT
    ).as_posix()


def load_font(size):

    candidates = [
        Path(r"C:\Windows\Fonts\arial.ttf"),
        Path(r"C:\Windows\Fonts\calibri.ttf")
    ]

    for candidate in candidates:

        if candidate.is_file():

            return ImageFont.truetype(
                str(candidate), size
            )

    return ImageFont.load_default()


def statistics(values):

    if not values:
        return None

    return {
        "minimum": min(values),
        "maximum": max(values),
        "mean": round(mean(values), 2),
        "median": median(values)
    }


def create_contact_sheet(samples):

    count = min(
        CONTACT_SHEET_SAMPLES,
        len(samples)
    )

    selected = random.Random(42).sample(
        samples, count
    )

    selected.sort(
        key=lambda item: item["sample_id"]
    )

    canvas_width = 1600

    row_height = 150

    header_height = 95

    canvas_height = (
        header_height +
        count * row_height
    )

    canvas = Image.new(
        "RGB",
        (canvas_width, canvas_height),
        "white"
    )

    draw = ImageDraw.Draw(canvas)

    title_font = load_font(30)
    text_font = load_font(21)
    info_font = load_font(17)

    draw.text(
        (25, 15),
        "OCR17 XIX - French Printed Text Validation",
        fill="black",
        font=title_font
    )

    draw.text(
        (25, 55),
        "Source images with published reference transcriptions",
        fill="#555555",
        font=info_font
    )

    for index, item in enumerate(selected):

        y = (
            header_height +
            index * row_height
        )

        if index % 2 == 0:

            draw.rectangle(
                (
                    0, y,
                    canvas_width,
                    y + row_height
                ),
                fill="#F1F3F5"
            )

        image_path = (
            PROJECT_ROOT /
            item["image_file"]
        )

        with Image.open(image_path) as source:

            image = ImageOps.exif_transpose(
                source
            ).convert("RGB")

        scale = min(
            1500 / image.width,
            70 / image.height,
            4
        )

        size = (
            max(1, int(image.width * scale)),
            max(1, int(image.height * scale))
        )

        image = image.resize(
            size,
            Image.Resampling.LANCZOS
        )

        label = (
            item["sample_id"] +
            " | " +
            str(item["width"]) +
            " x " +
            str(item["height"])
        )

        draw.text(
            (25, y + 8),
            label,
            fill="#444444",
            font=info_font
        )

        canvas.paste(
            image,
            (25, y + 32)
        )

        reference = (
            "GT: " +
            item["reference_text"]
        )

        while (
            draw.textlength(
                reference,
                font=text_font
            ) > canvas_width - 50
        ):
            reference = reference[:-4] + "..."

        draw.text(
            (25, y + 110),
            reference,
            fill="black",
            font=text_font
        )

    output_path = (
        OUTPUT_DIR /
        "reference_contact_sheet.png"
    )

    canvas.save(output_path)

    return [
        item["sample_id"]
        for item in selected
    ]


def main():

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    if not SOURCE_DIR.is_dir():

        raise FileNotFoundError(
            SOURCE_DIR
        )

    images = sorted(
        SOURCE_DIR.glob("*.png")
    )

    references = sorted(
        SOURCE_DIR.glob("*.gt.txt")
    )

    samples = []

    invalid_samples = []

    duplicate_groups = defaultdict(list)

    print("=" * 75)
    print("OCR17 HISTORICAL VALIDATION DATASET")
    print("=" * 75)

    print("Dataset ID:", DATASET_ID)

    print("Source:", SOURCE_REPOSITORY)

    print("Commit:", SOURCE_COMMIT)

    print("Images:", len(images))

    print("References:", len(references))

    for image_path in images:

        sample_id = image_path.stem

        reference_path = (
            SOURCE_DIR /
            f"{sample_id}.gt.txt"
        )

        try:

            if not reference_path.is_file():

                raise FileNotFoundError(
                    reference_path
                )

            reference = (
                reference_path.read_text(
                    encoding="utf-8-sig"
                ).strip()
            )

            normalized = (
                engine.normalize_text(reference)
            )

            with Image.open(image_path) as image:

                width, height = image.size

                image_mode = image.mode

                image.verify()

            if not reference:

                raise ValueError(
                    "Empty reference transcription"
                )

            checksum = sha256_file(
                image_path
            )

            duplicate_groups[checksum].append(
                sample_id
            )

            samples.append({
                "sample_id": sample_id,

                "image_file":
                    relative_path(image_path),

                "reference_file":
                    relative_path(reference_path),

                "reference_text": reference,

                "normalized_reference":
                    normalized,

                "strict_characters":
                    len(engine.normalize_strict(
                        reference
                    )),

                "normalized_characters":
                    len(normalized),

                "normalized_words":
                    len(normalized.split()),

                "width": width,

                "height": height,

                "image_mode": image_mode,

                "image_size_bytes":
                    image_path.stat().st_size,

                "image_sha256": checksum,

                "reference_sha256":
                    sha256_file(reference_path),

                "short_reference":
                    len(normalized) < 5,

                "normalization_empty":
                    not bool(normalized),

                "language": "fra",

                "text_type": "printed"
            })

        except Exception as error:

            invalid_samples.append({
                "sample_id": sample_id,

                "error": str(error)
            })

    duplicates = [
        {
            "image_sha256": checksum,
            "sample_ids": ids
        }
        for checksum, ids in duplicate_groups.items()
        if len(ids) > 1
    ]

    if not samples:

        raise RuntimeError(
            "No valid samples found"
        )

    preview_samples = create_contact_sheet(
        samples
    )

    summary = {
        "dataset_id": DATASET_ID,

        "dataset_name": "OCR17",

        "source_repository":
            SOURCE_REPOSITORY,

        "source_commit": SOURCE_COMMIT,

        "source_subset": "Testing_data/XIX",

        "language": "French",

        "language_code": "fra",

        "historical_period": "19th century",

        "text_type": "printed",

        "unit": "presegmented_text_image",

        "total_images": len(images),

        "total_reference_files":
            len(references),

        "valid_samples": len(samples),

        "invalid_samples_count":
            len(invalid_samples),

        "strict_reference_characters": sum(
            item["strict_characters"]
            for item in samples
        ),

        "normalized_reference_characters": sum(
            item["normalized_characters"]
            for item in samples
        ),

        "normalized_reference_words": sum(
            item["normalized_words"]
            for item in samples
        ),

        "short_reference_samples": sum(
            item["short_reference"]
            for item in samples
        ),

        "normalization_empty_samples": sum(
            item["normalization_empty"]
            for item in samples
        ),

        "duplicate_image_groups":
            len(duplicates),

        "image_width_statistics": statistics([
            item["width"]
            for item in samples
        ]),

        "image_height_statistics": statistics([
            item["height"]
            for item in samples
        ]),

        "reference_length_statistics": statistics([
            item["normalized_characters"]
            for item in samples
        ]),

        "contact_sheet_sample_ids":
            preview_samples,

        "contact_sheet_random_seed": 42,

        "published_reference_transcriptions": True,

        "local_human_verification_completed": False,

        "training_overlap_verified": False,

        "full_page_validation": False,

        "source_images_modified": False,

        "production_approved": False,

        "invalid_samples": invalid_samples,

        "duplicates": duplicates,

        "samples": samples
    }

    manifest_path = (
        OUTPUT_DIR /
        "dataset_manifest.json"
    )

    manifest_path.write_text(
        json.dumps(
            summary,
            indent=4,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    print("\n" + "=" * 75)

    print("OCR17 DATASET PREPARATION COMPLETED")

    print("=" * 75)

    keys = [
        "total_images",
        "total_reference_files",
        "valid_samples",
        "invalid_samples_count",
        "strict_reference_characters",
        "normalized_reference_characters",
        "normalized_reference_words",
        "short_reference_samples",
        "normalization_empty_samples",
        "duplicate_image_groups",
        "image_width_statistics",
        "image_height_statistics",
        "reference_length_statistics"
    ]

    for key in keys:

        print(
            key.replace("_", " ").capitalize(),
            ":",
            summary[key]
        )

    print(
        "Contact sheet samples:",
        len(preview_samples)
    )

    print("Training overlap verified: False")

    print("Manifest:", manifest_path)

    print("Output directory:", OUTPUT_DIR)

    print("=" * 75)


if __name__ == "__main__":
    main()
