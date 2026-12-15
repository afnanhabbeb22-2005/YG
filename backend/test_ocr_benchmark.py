
import os
import json
from pathlib import Path
from time import perf_counter


PROJECT_ROOT = Path(__file__).resolve().parent.parent

MODEL_ROOT = PROJECT_ROOT / "models"
STORAGE_ROOT = PROJECT_ROOT / "storage"

PAGE_ID = "63c42689-821f-414f-868b-d9678e1b409f"


# Configure model storage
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


PROCESSED_DIR = (
    STORAGE_ROOT / "processed" / PAGE_ID
)

CROPPED_DIR = (
    STORAGE_ROOT / "cropped" / PAGE_ID
)

OUTPUT_DIR = (
    STORAGE_ROOT /
    "ocr_results" /
    PAGE_ID /
    "benchmark"
)


VARIANTS = [
    "original",
    "grayscale",
    "denoised",
    "background_corrected",
    "enhanced",
    "sharpened",
    "sauvola",
    "otsu"
]


def load_crop_coordinates():

    metadata_path = CROPPED_DIR / "regions.json"

    with metadata_path.open(
        "r", encoding="utf-8"
    ) as file:

        metadata = json.load(file)

    region = next(
        item for item in metadata["regions"]
        if item["region_number"] == 1
    )

    return region["bbox"]


def prepare_variant(variant, bbox):

    if variant == "original":

        image_path = CROPPED_DIR / "region_001.png"

        image = cv2.imread(str(image_path))

        if image is None:
            raise ValueError("Unable to load original crop")

        return image

    image_path = PROCESSED_DIR / f"{variant}.png"

    image = cv2.imread(str(image_path))

    if image is None:
        raise ValueError(
            f"Unable to load variant: {variant}"
        )

    x1, y1, x2, y2 = bbox

    height, width = image.shape[:2]

    if not (
        0 <= x1 < x2 <= width
        and 0 <= y1 < y2 <= height
    ):
        raise ValueError("Invalid crop coordinates")

    cropped = image[y1:y2, x1:x2]

    return cropped.copy()


def recognize_variant(ocr, variant, image, bbox):

    variant_dir = OUTPUT_DIR / variant

    variant_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    input_path = variant_dir / "input.png"

    if not cv2.imwrite(str(input_path), image):
        raise IOError("Unable to save input image")

    start_time = perf_counter()

    results = list(
        ocr.predict(str(input_path))
    )

    elapsed_time = perf_counter() - start_time

    lines = []

    preview = image.copy()

    offset_x, offset_y = bbox[:2]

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

            lines.append({
                "line_number": len(lines) + 1,
                "text": text,
                "confidence": round(score, 4),
                "polygon": points.tolist(),
                "original_page_polygon": (
                    original_points.tolist()
                ),
                "review_required": score < 0.80
            })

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

    total_lines = len(lines)

    average_confidence = (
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

    high_confidence_count = (
        total_lines - review_count
    )

    raw_text = "\n".join(
        line["text"]
        for line in lines
    )

    character_count = sum(
        len(line["text"])
        for line in lines
    )

    statistics = {
        "variant": variant,
        "total_lines": total_lines,
        "average_confidence": round(
            average_confidence, 4
        ),
        "high_confidence_lines": (
            high_confidence_count
        ),
        "review_required_lines": review_count,
        "character_count": character_count,
        "processing_time_seconds": round(
            elapsed_time, 2
        )
    }

    detailed_result = {
        "page_id": PAGE_ID,
        "engine": "PaddleOCR",
        "detection_model": "PP-OCRv5_mobile_det",
        "recognition_model": "latin_PP-OCRv5_mobile_rec",
        "crop_bbox": bbox,
        **statistics,
        "raw_text": raw_text,
        "lines": lines
    }

    with (
        variant_dir / "ocr_result.json"
    ).open("w", encoding="utf-8") as file:

        json.dump(
            detailed_result,
            file,
            indent=4,
            ensure_ascii=False
        )

    (variant_dir / "raw_text.txt").write_text(
        raw_text,
        encoding="utf-8"
    )

    if not cv2.imwrite(
        str(variant_dir / "ocr_preview.png"),
        preview
    ):
        raise IOError("Unable to save OCR preview")

    return statistics


def main():

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    bbox = load_crop_coordinates()

    print("=" * 70)
    print("Historical Document AI - OCR Benchmark")
    print("=" * 70)

    print("Page ID:", PAGE_ID)
    print("Crop coordinates:", bbox)

    print("\nInitializing OCR models...")

    # Initialize only once and reuse for all variants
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

    benchmark_results = []
    failures = []

    benchmark_start = perf_counter()

    for index, variant in enumerate(
        VARIANTS, start=1
    ):

        print("\n" + "-" * 70)

        print(
            f"[{index}/{len(VARIANTS)}] "
            f"Testing: {variant}"
        )

        try:

            image = prepare_variant(
                variant, bbox
            )

            result = recognize_variant(
                ocr,
                variant,
                image,
                bbox
            )

            benchmark_results.append(result)

            print(
                "Recognized lines:",
                result["total_lines"]
            )

            print(
                "Average confidence:",
                f'{result["average_confidence"]:.2%}'
            )

            print(
                "High confidence lines:",
                result["high_confidence_lines"]
            )

            print(
                "Review required:",
                result["review_required_lines"]
            )

            print(
                "Processing time:",
                result["processing_time_seconds"],
                "seconds"
            )

        except Exception as error:

            print("Variant failed:", str(error))

            failures.append({
                "variant": variant,
                "error": str(error)
            })

    if not benchmark_results:
        raise RuntimeError("All benchmark variants failed")

    # Rank by confidence for inspection only.
    # This is not an accuracy ranking.
    ranked_results = sorted(
        benchmark_results,
        key=lambda item: item["average_confidence"],
        reverse=True
    )

    total_time = perf_counter() - benchmark_start

    summary = {
        "page_id": PAGE_ID,
        "crop_bbox": bbox,
        "total_variants_tested": len(VARIANTS),
        "successful_variants": len(ranked_results),
        "failed_variants": failures,
        "ranking_metric": "average_confidence",
        "total_processing_time_seconds": round(
            total_time, 2
        ),
        "results": ranked_results
    }

    with (
        OUTPUT_DIR / "benchmark_summary.json"
    ).open("w", encoding="utf-8") as file:

        json.dump(
            summary,
            file,
            indent=4,
            ensure_ascii=False
        )

    print("\n" + "=" * 85)
    print("OCR BENCHMARK RESULTS")
    print("=" * 85)

    print(
        f'{"Variant":<23}'
        f'{"Lines":>8}'
        f'{"Confidence":>14}'
        f'{"High":>8}'
        f'{"Review":>9}'
        f'{"Chars":>9}'
        f'{"Time":>10}'
    )

    print("-" * 85)

    for result in ranked_results:

        print(
            f'{result["variant"]:<23}'
            f'{result["total_lines"]:>8}'
            f'{result["average_confidence"]:>13.2%}'
            f'{result["high_confidence_lines"]:>8}'
            f'{result["review_required_lines"]:>9}'
            f'{result["character_count"]:>9}'
            f'{result["processing_time_seconds"]:>9.2f}s'
        )

    print("-" * 85)

    print(
        "Highest average confidence:",
        ranked_results[0]["variant"]
    )

    print(
        "Total benchmark time:",
        round(total_time, 2),
        "seconds"
    )

    print("Failed variants:", len(failures))

    print(
        "Benchmark summary:",
        OUTPUT_DIR / "benchmark_summary.json"
    )

    print("=" * 85)


if __name__ == "__main__":
    main()
