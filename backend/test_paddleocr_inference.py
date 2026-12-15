
import os
import json
from pathlib import Path
from time import perf_counter


# Project configuration
PROJECT_ROOT = Path(__file__).resolve().parent.parent

MODEL_ROOT = PROJECT_ROOT / "models"
STORAGE_ROOT = PROJECT_ROOT / "storage"

PAGE_ID = "63c42689-821f-414f-868b-d9678e1b409f"


# Configure model cache
os.environ["PADDLE_PDX_CACHE_HOME"] = str(
    MODEL_ROOT / "paddleocr"
)

os.environ["PADDLE_HOME"] = str(
    MODEL_ROOT / "paddleocr"
)

os.environ["HF_HOME"] = str(
    MODEL_ROOT / "huggingface"
)


import cv2
import numpy as np

from paddleocr import PaddleOCR


INPUT_IMAGE = (
    STORAGE_ROOT /
    "cropped" /
    PAGE_ID /
    "region_001.png"
)


OUTPUT_DIR = (
    STORAGE_ROOT /
    "ocr_results" /
    PAGE_ID /
    "paddleocr"
)


def main():

    if not INPUT_IMAGE.is_file():
        raise FileNotFoundError(INPUT_IMAGE)

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    print("=" * 60)
    print("Historical Document AI - First OCR Test")
    print("=" * 60)

    print("Input image:", INPUT_IMAGE)

    # Load crop metadata
    metadata_path = INPUT_IMAGE.parent / "regions.json"

    with metadata_path.open("r", encoding="utf-8") as file:
        metadata = json.load(file)

    region = next(
        item for item in metadata["regions"]
        if item["region_number"] == 1
    )

    offset_x, offset_y = region["bbox"][:2]

    print("\nInitializing PaddleOCR...")

    ocr = PaddleOCR(
        text_detection_model_name="PP-OCRv5_mobile_det",
        text_recognition_model_name="latin_PP-OCRv5_mobile_rec",

        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,

        device="cpu",
        cpu_threads=6,
        enable_mkldnn=False,

        text_recognition_batch_size=4,

        text_rec_score_thresh=0.0
    )

    print("\nStarting OCR inference...\n")

    start_time = perf_counter()

    results = ocr.predict(str(INPUT_IMAGE))

    elapsed_time = perf_counter() - start_time

    extracted_lines = []

    preview = cv2.imread(str(INPUT_IMAGE))

    if preview is None:
        raise ValueError("Unable to load preview image")

    for result in results:

        texts = result["rec_texts"]
        scores = result["rec_scores"]
        polygons = result["rec_polys"]

        for text, score, polygon in zip(
            texts,
            scores,
            polygons
        ):

            if not text.strip():
                continue

            score = float(score)

            points = np.asarray(
                polygon,
                dtype=np.int32
            )

            original_points = (
                points +
                np.array([offset_x, offset_y])
            )

            line_number = len(extracted_lines) + 1

            extracted_lines.append({
                "line_number": line_number,
                "text": text,
                "confidence": round(score, 4),
                "polygon": points.tolist(),
                "original_page_polygon": (
                    original_points.tolist()
                ),
                "review_required": score < 0.80
            })

            # Green: higher confidence
            # Orange: manual review required
            color = (
                (0, 255, 0)
                if score >= 0.80
                else (0, 165, 255)
            )

            cv2.polylines(
                preview,
                [points.reshape(-1, 1, 2)],
                True,
                color,
                2
            )

            x, y = points[0]

            cv2.putText(
                preview,
                str(line_number),
                (int(x), max(20, int(y) - 4)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                color,
                1
            )

            print(
                f"[{line_number:03d}] "
                f"[{score:.2%}] {text}"
            )

    # Calculate recognition statistics
    total_lines = len(extracted_lines)

    average_confidence = (
        sum(
            line["confidence"]
            for line in extracted_lines
        ) / total_lines
        if total_lines else 0
    )

    review_count = sum(
        line["review_required"]
        for line in extracted_lines
    )

    raw_text = "\n".join(
        line["text"]
        for line in extracted_lines
    )

    output = {
        "page_id": PAGE_ID,
        "engine": "PaddleOCR",
        "engine_version": "3.2.0",
        "detection_model": "PP-OCRv5_mobile_det",
        "recognition_model": "latin_PP-OCRv5_mobile_rec",
        "device": "cpu",
        "input_image": INPUT_IMAGE.relative_to(
            STORAGE_ROOT
        ).as_posix(),
        "language_hint": "fr",
        "region_number": 1,
        "crop_bbox": region["bbox"],
        "total_lines": total_lines,
        "average_confidence": round(
            average_confidence,
            4
        ),
        "review_required_lines": review_count,
        "processing_time_seconds": round(
            elapsed_time,
            2
        ),
        "raw_text": raw_text,
        "lines": extracted_lines
    }

    # Save structured JSON output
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

    # Save extracted plain text
    text_path = OUTPUT_DIR / "raw_text.txt"

    text_path.write_text(
        raw_text,
        encoding="utf-8"
    )

    # Save detection preview
    preview_path = OUTPUT_DIR / "ocr_preview.png"

    if not cv2.imwrite(str(preview_path), preview):
        raise IOError("Failed to save OCR preview")

    print("\n" + "=" * 60)
    print("OCR INFERENCE COMPLETED")
    print("=" * 60)

    print("Total recognized lines:", total_lines)

    print(
        "Average confidence:",
        f"{average_confidence:.2%}"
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

    print("=" * 60)


if __name__ == "__main__":
    main()
