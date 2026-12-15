
import json
import unicodedata

from pathlib import Path
from time import perf_counter
from importlib.metadata import version

import torch

from PIL import Image, ImageDraw

from kraken import rpred
from kraken.lib import models
from kraken.containers import (
    Segmentation,
    BaselineLine
)


# Project configuration
PROJECT_ROOT = Path(__file__).resolve().parent.parent

MODEL_ROOT = PROJECT_ROOT / "models"
STORAGE_ROOT = PROJECT_ROOT / "storage"

PAGE_ID = "63c42689-821f-414f-868b-d9678e1b409f"

MODEL_NAME = "McCATMuS_nfd_nofix_V1.mlmodel"

REVIEW_THRESHOLD = 0.80


INPUT_IMAGE = (
    STORAGE_ROOT /
    "cropped" /
    PAGE_ID /
    "region_001.png"
)

KRAKEN_OUTPUT = (
    STORAGE_ROOT /
    "ocr_results" /
    PAGE_ID /
    "kraken"
)

SEGMENTATION_FILE = (
    KRAKEN_OUTPUT /
    "segmentation" /
    "segmentation_result.json"
)

OUTPUT_DIR = KRAKEN_OUTPUT / "recognition"


# CPU configuration
torch.set_num_threads(6)


def find_model():

    model_files = sorted(
        (MODEL_ROOT / "kraken").rglob(MODEL_NAME)
    )

    if not model_files:
        raise FileNotFoundError(
            f"Model not found: {MODEL_NAME}"
        )

    return model_files[0]


def load_segmentation():

    if not SEGMENTATION_FILE.is_file():
        raise FileNotFoundError(
            SEGMENTATION_FILE
        )

    with SEGMENTATION_FILE.open(
        "r", encoding="utf-8"
    ) as file:

        metadata = json.load(file)

    baseline_lines = []

    for line in metadata["lines"]:

        if not line["valid_boundary"]:
            continue

        if len(line["baseline"]) < 2:
            continue

        baseline_lines.append(
            BaselineLine(
                id=line["line_id"],

                baseline=[
                    tuple(point)
                    for point in line["baseline"]
                ],

                boundary=[
                    tuple(point)
                    for point in line["boundary"]
                ]
            )
        )

    segmentation = Segmentation(
        type="baselines",
        imagename=str(INPUT_IMAGE),
        text_direction="horizontal-lr",
        lines=baseline_lines,
        regions={},
        script_detection=False
    )

    return segmentation, metadata


def main():

    print("=" * 70)
    print("Historical Document AI - Kraken HTR")
    print("=" * 70)

    print("Kraken version:", version("kraken"))
    print("PyTorch version:", torch.__version__)
    print("Device: CPU")
    print("CPU threads:", torch.get_num_threads())

    if not INPUT_IMAGE.is_file():
        raise FileNotFoundError(INPUT_IMAGE)

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    # Load source image
    image = Image.open(INPUT_IMAGE).convert("RGB")

    print("\nInput image:", INPUT_IMAGE)
    print("Image dimensions:", image.size)

    # Find and load recognition model
    model_path = find_model()

    print("\nRecognition model:", model_path.name)
    print("Loading historical handwriting model...")

    load_start = perf_counter()

    model = models.load_any(
        str(model_path),
        device="cpu"
    )

    model_load_time = perf_counter() - load_start

    print(
        "Model loaded successfully in",
        round(model_load_time, 2),
        "seconds"
    )

    # Reuse existing segmentation
    segmentation, metadata = load_segmentation()

    offset_x, offset_y = metadata["crop_bbox"][:2]

    print(
        "\nExisting segmented lines:",
        len(segmentation.lines)
    )

    print("Reusing saved segmentation metadata")

    if not segmentation.lines:
        raise ValueError(
            "No valid segmented lines available"
        )

    # Create recognition preview
    preview = image.copy()
    draw = ImageDraw.Draw(preview)

    extracted_lines = []
    all_character_scores = []

    print("\nStarting historical text recognition...\n")

    start_time = perf_counter()

    predictions = rpred.rpred(
    model,
    image,
    segmentation
)


    for index, record in enumerate(
        predictions,
        start=1
    ):

        # Preserve model's original transcription
        original_text = record.prediction or ""

        # Normalize Unicode accents for display
        text = unicodedata.normalize(
            "NFC",
            original_text
        ).strip()

        character_scores = [
            float(score)
            for score in record.confidences
        ]

        all_character_scores.extend(
            character_scores
        )

        confidence = (
            sum(character_scores) /
            len(character_scores)
            if character_scores else 0.0
        )

        line = record

        boundary = [
            [int(x), int(y)]
            for x, y in (line.boundary or [])
        ]

        baseline = [
            [int(x), int(y)]
            for x, y in (line.baseline or [])
        ]

        original_boundary = [
            [x + offset_x, y + offset_y]
            for x, y in boundary
        ]

        original_baseline = [
            [x + offset_x, y + offset_y]
            for x, y in baseline
        ]

        review_required = (
            not text
            or confidence < REVIEW_THRESHOLD
        )

        extracted_lines.append({
            "line_number": index,
            "line_id": str(line.id),
            "text": text,
            "original_prediction": original_text,

            "confidence": round(
                confidence, 4
            ),

            "character_confidences": [
                round(score, 4)
                for score in character_scores
            ],

            "baseline": baseline,
            "boundary": boundary,

            "original_page_baseline": (
                original_baseline
            ),

            "original_page_boundary": (
                original_boundary
            ),

            "review_required": review_required
        })

        # Draw confidence-based polygons
        color = (
            (255, 165, 0)
            if review_required
            else (0, 255, 0)
        )

        if len(boundary) >= 3:

            draw.polygon(
                [tuple(point) for point in boundary],
                outline=color,
                width=3
            )

        if baseline:

            x, y = baseline[0]

            draw.text(
                (x, max(0, y - 15)),
                str(index),
                fill=color
            )

        print(
            f"[{index:03d}] "
            f"[{confidence:.2%}] "
            f"{text or '[EMPTY]'}"
        )

    elapsed_time = perf_counter() - start_time

    # Recognition statistics
    recognized_lines = [
        line for line in extracted_lines
        if line["text"]
    ]

    total_lines = len(extracted_lines)

    recognized_count = len(recognized_lines)

    empty_count = total_lines - recognized_count

    average_line_confidence = (
        sum(
            line["confidence"]
            for line in recognized_lines
        ) / recognized_count
        if recognized_count else 0
    )

    average_character_confidence = (
        sum(all_character_scores) /
        len(all_character_scores)
        if all_character_scores else 0
    )

    review_count = sum(
        line["review_required"]
        for line in extracted_lines
    )

    raw_text = "\n".join(
        line["text"]
        for line in extracted_lines
    )

    character_count = sum(
        len(line["text"])
        for line in extracted_lines
    )

    output = {
        "page_id": PAGE_ID,
        "engine": "Kraken",
        "engine_version": version("kraken"),
        "recognition_model": MODEL_NAME,
        "segmentation_model": "default_blla",
        "device": "cpu",

        "input_image": INPUT_IMAGE.relative_to(
            STORAGE_ROOT
        ).as_posix(),

        "crop_bbox": metadata["crop_bbox"],

        "segmented_lines": len(segmentation.lines),
        "total_prediction_records": total_lines,
        "total_lines": recognized_count,
        "empty_lines": empty_count,

        "character_count": character_count,

        "average_line_confidence": round(
            average_line_confidence, 4
        ),

        "average_character_confidence": round(
            average_character_confidence, 4
        ),

        "review_required_lines": review_count,

        "review_threshold": REVIEW_THRESHOLD,

        "model_load_time_seconds": round(
            model_load_time, 2
        ),

        "processing_time_seconds": round(
            elapsed_time, 2
        ),

        "raw_text": raw_text,
        "lines": extracted_lines
    }

    # Save JSON output
    json_path = OUTPUT_DIR / "ocr_result.json"

    with json_path.open(
        "w", encoding="utf-8"
    ) as file:

        json.dump(
            output,
            file,
            indent=4,
            ensure_ascii=False
        )

    # Save text transcription
    text_path = OUTPUT_DIR / "raw_text.txt"

    text_path.write_text(
        raw_text,
        encoding="utf-8"
    )

    # Save recognition preview
    preview_path = OUTPUT_DIR / "ocr_preview.png"

    preview.save(preview_path)

    print("\n" + "=" * 70)
    print("KRAKEN HISTORICAL RECOGNITION COMPLETED")
    print("=" * 70)

    print("Segmented lines:", len(segmentation.lines))
    print("Prediction records:", total_lines)
    print("Recognized lines:", recognized_count)
    print("Empty lines:", empty_count)
    print("Character count:", character_count)

    print(
        "Average line confidence:",
        f"{average_line_confidence:.2%}"
    )

    print(
        "Average character confidence:",
        f"{average_character_confidence:.2%}"
    )

    print("Lines requiring review:", review_count)

    print(
        "Recognition processing time:",
        round(elapsed_time, 2),
        "seconds"
    )

    print("\nGenerated files:")

    print("JSON:", json_path)
    print("Text:", text_path)
    print("Preview:", preview_path)

    print("=" * 70)


if __name__ == "__main__":
    main()
