
import json
import os

from pathlib import Path
from time import perf_counter
from collections import defaultdict

import cv2
import pytesseract

from pytesseract import Output


# Project configuration
PROJECT_ROOT = Path(__file__).resolve().parent.parent

MODEL_ROOT = PROJECT_ROOT / "models"
STORAGE_ROOT = PROJECT_ROOT / "storage"

PAGE_ID = "63c42689-821f-414f-868b-d9678e1b409f"


# Limit CPU threads for initial testing
os.environ["OMP_THREAD_LIMIT"] = "6"


# Tesseract configuration
pytesseract.pytesseract.tesseract_cmd = str(
    MODEL_ROOT / "tesseract" / "tesseract.exe"
)


TESSDATA_DIR = MODEL_ROOT / "tesseract_best"

# Configure Tesseract language model directory
os.environ["TESSDATA_PREFIX"] = str(
    TESSDATA_DIR.resolve()
)

LANGUAGE = "fra"

CONFIG = "--oem 1 --psm 3"



# Input image
INPUT_IMAGE = (
    STORAGE_ROOT /
    "cropped" /
    PAGE_ID /
    "region_001.png"
)


# Output directory
OUTPUT_DIR = (
    STORAGE_ROOT /
    "ocr_results" /
    PAGE_ID /
    "tesseract"
)


def main():

    if not INPUT_IMAGE.is_file():
        raise FileNotFoundError(INPUT_IMAGE)

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    print("=" * 65)
    print("Historical Document AI - Tesseract OCR")
    print("=" * 65)

    print(
        "Tesseract version:",
        pytesseract.get_tesseract_version()
    )

    print("Language:", LANGUAGE)
    print("Input image:", INPUT_IMAGE)

    # Load image
    image = cv2.imread(str(INPUT_IMAGE))

    if image is None:
        raise ValueError("Unable to load input image")

    rgb_image = cv2.cvtColor(
        image,
        cv2.COLOR_BGR2RGB
    )

    preview = image.copy()

    # Load original-page crop coordinates
    metadata_path = INPUT_IMAGE.parent / "regions.json"

    with metadata_path.open(
        "r",
        encoding="utf-8"
    ) as file:

        metadata = json.load(file)

    region = next(
        item for item in metadata["regions"]
        if item["region_number"] == 1
    )

    offset_x, offset_y = region["bbox"][:2]

    print("\nStarting Tesseract OCR...\n")

    start_time = perf_counter()

    # Extract text, confidence and coordinates
    data = pytesseract.image_to_data(
        rgb_image,
        lang=LANGUAGE,
        config=CONFIG,
        output_type=Output.DICT
    )

    elapsed_time = perf_counter() - start_time

    words = []

    grouped_lines = defaultdict(list)

    # Process recognized words
    for index in range(len(data["text"])):

        text = data["text"][index].strip()

        confidence = float(data["conf"][index])

        if not text or confidence < 0:
            continue

        x = int(data["left"][index])
        y = int(data["top"][index])

        width = int(data["width"][index])
        height = int(data["height"][index])

        word = {
            "word_number": len(words) + 1,
            "text": text,
            "confidence": round(
                confidence / 100,
                4
            ),
            "bbox": [
                x,
                y,
                x + width,
                y + height
            ],
            "original_page_bbox": [
                x + offset_x,
                y + offset_y,
                x + width + offset_x,
                y + height + offset_y
            ],
            "review_required": confidence < 80
        }

        words.append(word)

        # Group words belonging to the same text line
        line_key = (
            data["page_num"][index],
            data["block_num"][index],
            data["par_num"][index],
            data["line_num"][index]
        )

        grouped_lines[line_key].append(word)

        # Draw confidence-based bounding boxes
        color = (
            (0, 255, 0)
            if confidence >= 80
            else (0, 165, 255)
        )

        cv2.rectangle(
            preview,
            (x, y),
            (x + width, y + height),
            color,
            2
        )

    # Reconstruct text lines
    lines = []

    for line_words in grouped_lines.values():

        line_text = " ".join(
            word["text"]
            for word in line_words
        )

        line_confidence = (
            sum(
                word["confidence"]
                for word in line_words
            ) / len(line_words)
        )

        x1 = min(
            word["bbox"][0]
            for word in line_words
        )

        y1 = min(
            word["bbox"][1]
            for word in line_words
        )

        x2 = max(
            word["bbox"][2]
            for word in line_words
        )

        y2 = max(
            word["bbox"][3]
            for word in line_words
        )

        line = {
            "line_number": len(lines) + 1,
            "text": line_text,
            "confidence": round(
                line_confidence,
                4
            ),
            "bbox": [x1, y1, x2, y2],
            "original_page_bbox": [
                x1 + offset_x,
                y1 + offset_y,
                x2 + offset_x,
                y2 + offset_y
            ],
            "review_required": (
                line_confidence < 0.80
            )
        }

        lines.append(line)

        print(
            f'[{line["line_number"]:03d}] '
            f'[{line_confidence:.2%}] '
            f'{line_text}'
        )

    # Recognition statistics
    total_words = len(words)
    total_lines = len(lines)

    average_word_confidence = (
        sum(
            word["confidence"]
            for word in words
        ) / total_words
        if total_words else 0
    )

    average_line_confidence = (
        sum(
            line["confidence"]
            for line in lines
        ) / total_lines
        if total_lines else 0
    )

    review_count = sum(
        line["review_required"]
        for line in lines
    )

    raw_text = "\n".join(
        line["text"]
        for line in lines
    )

    character_count = sum(
        len(line["text"])
        for line in lines
    )

    output = {
        "page_id": PAGE_ID,
        "engine": "Tesseract",
        "engine_version": str(
            pytesseract.get_tesseract_version()
        ),
        "model_family": "tessdata_best",
        "language": LANGUAGE,
        "device": "cpu",
        "oem": 1,
        "psm": 3,
        "input_image": INPUT_IMAGE.relative_to(
            STORAGE_ROOT
        ).as_posix(),
        "crop_bbox": region["bbox"],
        "total_words": total_words,
        "total_lines": total_lines,
        "character_count": character_count,
        "average_word_confidence": round(
            average_word_confidence,
            4
        ),
        "average_line_confidence": round(
            average_line_confidence,
            4
        ),
        "review_required_lines": review_count,
        "processing_time_seconds": round(
            elapsed_time,
            2
        ),
        "raw_text": raw_text,
        "lines": lines,
        "words": words
    }

    # Save structured OCR output
    json_path = OUTPUT_DIR / "ocr_result.json"

    with json_path.open(
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            output,
            file,
            indent=4,
            ensure_ascii=False
        )

    # Save plain text output
    text_path = OUTPUT_DIR / "raw_text.txt"

    text_path.write_text(
        raw_text,
        encoding="utf-8"
    )

    # Save recognition preview
    preview_path = OUTPUT_DIR / "ocr_preview.png"

    if not cv2.imwrite(
        str(preview_path),
        preview
    ):
        raise IOError("Unable to save OCR preview")

    print("\n" + "=" * 65)
    print("TESSERACT OCR COMPLETED")
    print("=" * 65)

    print("Total recognized words:", total_words)
    print("Total recognized lines:", total_lines)
    print("Character count:", character_count)

    print(
        "Average word confidence:",
        f"{average_word_confidence:.2%}"
    )

    print(
        "Average line confidence:",
        f"{average_line_confidence:.2%}"
    )

    print("Lines requiring review:", review_count)

    print(
        "Processing time:",
        round(elapsed_time, 2),
        "seconds"
    )

    print("\nGenerated files:")

    print("JSON:", json_path)
    print("Text:", text_path)
    print("Preview:", preview_path)

    print("=" * 65)


if __name__ == "__main__":
    main()
