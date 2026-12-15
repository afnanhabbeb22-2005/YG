
import json

from pathlib import Path
from time import perf_counter

import paddle
import paddleocr

from paddleocr import TextRecognition

import benchmark_tesseract_printed as engine


# ==========================================================
# CONFIGURATION
# ==========================================================

PROJECT_ROOT = Path(__file__).resolve().parent.parent

ROOT = (
    PROJECT_ROOT /
    "datasets" /
    "historical_benchmark" /
    "independent_validation"
)

DOCUMENT_ID = "FRA_VAL_001"

INPUT_DIR = ROOT / "regions" / DOCUMENT_ID

MANIFEST_PATH = INPUT_DIR / "region_manifest.json"

RESULTS_DIR = ROOT / "results" / DOCUMENT_ID

OUTPUT_DIR = RESULTS_DIR / "paddle_printed"

TESSERACT_RESULT = (
    RESULTS_DIR /
    "tesseract_printed" /
    "benchmark_result.json"
)

MODEL_NAME = "latin_PP-OCRv5_mobile_rec"

MODEL_DIR = (
    PROJECT_ROOT /
    "models" /
    "paddleocr" /
    "official_models" /
    MODEL_NAME
)


# ==========================================================
# RECOGNITION FUNCTION
# ==========================================================

def recognize(model, image_path):

    results = list(
        model.predict(
            input=str(image_path),
            batch_size=1
        )
    )

    if len(results) != 1:

        raise RuntimeError(
            f"Expected one result, got {len(results)}"
        )

    result = results[0]

    payload = result.json

    if isinstance(payload, str):

        payload = json.loads(payload)

    data = payload.get("res", payload)

    prediction = str(
        data["rec_text"]
    ).strip()

    confidence = float(
        data["rec_score"]
    )

    return prediction, confidence


# ==========================================================
# MAIN BENCHMARK
# ==========================================================

def main():

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    if not MODEL_DIR.is_dir():

        raise FileNotFoundError(MODEL_DIR)

    manifest = json.loads(
        MANIFEST_PATH.read_text(
            encoding="utf-8"
        )
    )

    regions = manifest["regions"]

    print("=" * 75)

    print("PADDLEOCR HISTORICAL PRINTED OCR BENCHMARK")

    print("=" * 75)

    print("Document:", DOCUMENT_ID)

    print("PaddleOCR:", paddleocr.__version__)

    print("PaddlePaddle:", paddle.__version__)

    print("Model:", MODEL_NAME)

    print("Model directory:", MODEL_DIR)

    print("Device: CPU")

    print("CPU threads: 6")

    print("Text detection: Disabled")

    print("Preprocessing: None")

    print("Reference regions:", len(regions))

    # ------------------------------------------------------
    # LOAD MODEL
    # ------------------------------------------------------

    start = perf_counter()

    model = TextRecognition(
        model_name=MODEL_NAME,
        model_dir=str(MODEL_DIR),
        device="cpu",
        cpu_threads=6,
        enable_mkldnn=False
    )

    load_time = perf_counter() - start

    print(
        "Model loading time:",
        f"{load_time:.2f}s"
    )

    results = []

    total_strict_errors = 0
    total_strict_chars = 0

    total_char_errors = 0
    total_chars = 0

    total_word_errors = 0
    total_words = 0

    exact_matches = 0
    failures = 0
    empty_predictions = 0

    confidences = []

    benchmark_start = perf_counter()

    # ------------------------------------------------------
    # PROCESS ALL REFERENCE CROPS
    # ------------------------------------------------------

    for region in regions:

        reference_id = region["reference_id"]

        reference = region["reference_text"]

        image_path = (
            INPUT_DIR /
            region["image_file"]
        )

        start = perf_counter()

        error_message = None

        try:

            if not image_path.is_file():

                raise FileNotFoundError(
                    image_path
                )

            prediction, confidence = recognize(
                model,
                image_path
            )

            status = "success"

            confidences.append(confidence)

        except Exception as error:

            prediction = ""

            confidence = None

            status = "failed"

            error_message = str(error)

            failures += 1

        elapsed = perf_counter() - start

        if not prediction.strip():

            empty_predictions += 1

        # Use identical normalization functions
        # from the Tesseract benchmark.

        strict_ref = engine.normalize_strict(
            reference
        )

        strict_pred = engine.normalize_strict(
            prediction
        )

        ref = engine.normalize_text(reference)

        pred = engine.normalize_text(prediction)

        strict_errors = engine.edit_distance(
            strict_ref,
            strict_pred
        )

        char_errors = engine.edit_distance(
            ref,
            pred
        )

        word_errors = engine.edit_distance(
            ref.split(),
            pred.split()
        )

        total_strict_errors += strict_errors

        total_strict_chars += len(strict_ref)

        total_char_errors += char_errors

        total_chars += len(ref)

        total_word_errors += word_errors

        total_words += len(ref.split())

        exact_matches += int(ref == pred)

        cer = char_errors / max(1, len(ref))

        wer = (
            word_errors /
            max(1, len(ref.split()))
        )

        item = {
            "reference_id": reference_id,

            "image_file": region["image_file"],

            "bbox": region["bbox"],

            "reference": reference,

            "prediction": prediction,

            "normalized_reference": ref,

            "normalized_prediction": pred,

            "confidence": confidence,

            "strict_cer": (
                strict_errors /
                max(1, len(strict_ref))
            ),

            "normalized_cer": cer,

            "normalized_wer": wer,

            "exact_match": ref == pred,

            "status": status,

            "error": error_message,

            "processing_time_seconds": elapsed
        }

        results.append(item)

        print("\n" + "=" * 65)

        print(reference_id)

        print("GT :", reference)

        print("OCR:", prediction or "[EMPTY]")

        print("Status:", status)

        if confidence is not None:

            print(
                "Confidence:",
                f"{confidence:.2%}"
            )

        else:

            print("Confidence: unavailable")

        print(f"CER: {cer:.2%}")

        print(f"WER: {wer:.2%}")

        print(f"Time: {elapsed:.2f}s")

        if error_message:

            print("Error:", error_message)

    inference_time = (
        perf_counter() -
        benchmark_start
    )

    mean_confidence = (
        sum(confidences) / len(confidences)
        if confidences else None
    )

    # ------------------------------------------------------
    # BENCHMARK SUMMARY
    # ------------------------------------------------------

    summary = {
        "document_id": DOCUMENT_ID,

        "engine": "paddleocr",

        "model": MODEL_NAME,

        "paddleocr_version": paddleocr.__version__,

        "paddlepaddle_version": paddle.__version__,

        "device": "cpu",

        "cpu_threads": 6,

        "enable_mkldnn": False,

        "text_detection": False,

        "preprocessing": "none",

        "reference_regions": len(regions),

        "strict_reference_characters":
            total_strict_chars,

        "normalized_reference_characters":
            total_chars,

        "reference_words": total_words,

        "strict_character_errors":
            total_strict_errors,

        "normalized_character_errors":
            total_char_errors,

        "word_errors":
            total_word_errors,

        "strict_cer": (
            total_strict_errors /
            max(1, total_strict_chars)
        ),

        "normalized_cer": (
            total_char_errors /
            max(1, total_chars)
        ),

        "normalized_wer": (
            total_word_errors /
            max(1, total_words)
        ),

        "exact_matches": exact_matches,

        "failed_regions": failures,

        "empty_predictions": empty_predictions,

        "mean_model_confidence":
            mean_confidence,

        "model_loading_time_seconds":
            load_time,

        "processing_time_seconds":
            inference_time,

        "combined_measured_time_seconds":
            load_time + inference_time,

        "reference_type": "printed_candidate",

        "human_verified": False,

        "full_page_ground_truth": False,

        "training_overlap_verified": False,

        "results": results
    }

    # ------------------------------------------------------
    # SAVE RESULTS
    # ------------------------------------------------------

    (OUTPUT_DIR / "benchmark_result.json").write_text(
        json.dumps(
            summary,
            indent=4,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    (OUTPUT_DIR / "raw_text.txt").write_text(
        "\n".join(
            item["reference_id"] + ": " +
            item["prediction"]
            for item in results
        ),
        encoding="utf-8"
    )

    (OUTPUT_DIR / "reference_comparison.txt").write_text(
        "\n\n".join(
            item["reference_id"] +
            "\nGT: " + item["reference"] +
            "\nOCR: " + item["prediction"] +
            "\nCER: " +
            f'{item["normalized_cer"]:.2%}'
            for item in results
        ),
        encoding="utf-8"
    )

    # ------------------------------------------------------
    # FINAL TERMINAL SUMMARY
    # ------------------------------------------------------

    print("\n" + "=" * 75)

    print("PADDLEOCR PRINTED OCR BENCHMARK COMPLETED")

    print("=" * 75)

    print("Reference regions:", len(regions))

    print("Reference characters:", total_chars)

    print("Reference words:", total_words)

    print(
        "Strict CER:",
        f'{summary["strict_cer"]:.2%}'
    )

    print(
        "Normalized CER:",
        f'{summary["normalized_cer"]:.2%}'
    )

    print(
        "Normalized WER:",
        f'{summary["normalized_wer"]:.2%}'
    )

    print("Exact matches:", exact_matches)

    print("Failed regions:", failures)

    print("Empty predictions:", empty_predictions)

    if mean_confidence is not None:

        print(
            "Mean model confidence:",
            f"{mean_confidence:.2%}"
        )

    print(
        "Model loading time:",
        f"{load_time:.2f}s"
    )

    print(
        "Recognition processing time:",
        f"{inference_time:.2f}s"
    )

    print(
        "Combined measured time:",
        f"{load_time + inference_time:.2f}s"
    )

    # ------------------------------------------------------
    # COMPARE WITH TESSERACT
    # ------------------------------------------------------

    if TESSERACT_RESULT.is_file():

        old = json.loads(
            TESSERACT_RESULT.read_text(
                encoding="utf-8"
            )
        )

        # Confirm both engines used identical
        # reference regions, text and coordinates.

        old_inputs = [
            (
                item["reference_id"],
                item["reference"],
                item["bbox"]
            )
            for item in old["results"]
        ]

        new_inputs = [
            (
                item["reference_id"],
                item["reference"],
                item["bbox"]
            )
            for item in results
        ]

        if old_inputs != new_inputs:

            print(
                "Comparison skipped: "
                "reference inputs differ."
            )

            return

        old_cer = old["normalized_cer"]

        new_cer = summary["normalized_cer"]

        comparison = {
            "document_id": DOCUMENT_ID,

            "reference_inputs_match": True,

            "tesseract": {
                "normalized_cer": old_cer,

                "normalized_wer":
                    old["normalized_wer"],

                "exact_matches":
                    old["exact_matches"],

                "processing_time_seconds":
                    old["processing_time_seconds"]
            },

            "paddleocr": {
                "normalized_cer": new_cer,

                "normalized_wer":
                    summary["normalized_wer"],

                "exact_matches": exact_matches,

                "processing_time_seconds":
                    inference_time,

                "model_loading_time_seconds":
                    load_time
            },

            "cer_reduction_percentage_points":
                (old_cer - new_cer) * 100,

            "timing_note": (
                "Tesseract launches a separate process "
                "per crop. PaddleOCR loads its model once."
            ),

            "human_verified": False,

            "production_approved": False
        }

        (OUTPUT_DIR / "comparison.json").write_text(
            json.dumps(
                comparison,
                indent=4,
                ensure_ascii=False
            ),
            encoding="utf-8"
        )

        print("\n" + "=" * 75)

        print("TESSERACT VS PADDLEOCR COMPARISON")

        print("=" * 75)

        print("Reference inputs match: True")

        print(
            "Tesseract CER:",
            f"{old_cer:.2%}"
        )

        print(
            "PaddleOCR CER:",
            f"{new_cer:.2%}"
        )

        print(
            "CER reduction:",
            f"{(old_cer - new_cer) * 100:.2f}",
            "percentage points"
        )

        print(
            "Tesseract WER:",
            f'{old["normalized_wer"]:.2%}'
        )

        print(
            "PaddleOCR WER:",
            f'{summary["normalized_wer"]:.2%}'
        )

        print(
            "Tesseract exact matches:",
            old["exact_matches"]
        )

        print(
            "PaddleOCR exact matches:",
            exact_matches
        )

        print(
            "Tesseract processing time:",
            f'{old["processing_time_seconds"]:.2f}s'
        )

        print(
            "PaddleOCR recognition time:",
            f"{inference_time:.2f}s"
        )

    print("\nOutput directory:", OUTPUT_DIR)

    print("=" * 75)


if __name__ == "__main__":

    main()
