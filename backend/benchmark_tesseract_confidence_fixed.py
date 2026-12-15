
import csv
import io
import json
import subprocess

from pathlib import Path
from time import perf_counter

import benchmark_tesseract_printed as engine


# ==========================================================
# CONFIGURATION
# ==========================================================

INPUT_DIR = engine.INPUT_DIR

MANIFEST_PATH = engine.MANIFEST_PATH

TESSERACT_EXE = engine.TESSERACT_EXE

TESSDATA_DIR = engine.TESSDATA_DIR

RESULTS_DIR = engine.OUTPUT_DIR.parent

OUTPUT_DIR = RESULTS_DIR / "tesseract_confidence"

BASELINE_PATH = (
    RESULTS_DIR /
    "tesseract_printed" /
    "benchmark_result.json"
)

PADDLE_PATH = (
    RESULTS_DIR /
    "paddle_printed" /
    "benchmark_result.json"
)


# ==========================================================
# TSV CONFIDENCE EXTRACTION
# ==========================================================

def recognize_with_confidence(image_path):
    command = [
        str(TESSERACT_EXE),
        str(image_path),
        "stdout",
        "--tessdata-dir", str(TESSDATA_DIR),
        "-l", "fra",
        "--oem", "1",
        "--psm", "7",
        "-c", "tessedit_create_tsv=1"
    ]

    result = subprocess.run(
        command,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=120
    )

    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip())

    reader = csv.DictReader(
        io.StringIO(result.stdout.lstrip("\ufeff")),
        delimiter="\t",
        quoting=csv.QUOTE_NONE
    )

    required_columns = {
        "level", "text", "conf", "left", "top", "width", "height"
    }

    if not required_columns.issubset(set(reader.fieldnames or [])):
        raise RuntimeError(
            "Invalid Tesseract TSV output. "
            f"Received columns: {reader.fieldnames}. "
            f"Stderr: {result.stderr.strip()}"
        )

    words = []

    for row in reader:
        if row.get("level") != "5":
            continue

        text = (row.get("text") or "").strip()
        if not text:
            continue

        confidence = float(row["conf"])
        if not 0 <= confidence <= 100:
            raise RuntimeError(f"Invalid word confidence: {confidence}")

        left = int(row["left"])
        top = int(row["top"])
        width = int(row["width"])
        height = int(row["height"])

        words.append({
            "text": text,
            "confidence": confidence / 100,
            "bbox": [left, top, left + width, top + height]
        })

    if not words:
        raise RuntimeError("No valid words extracted from TSV output")

    prediction = " ".join(word["text"] for word in words)
    total_characters = sum(len(word["text"]) for word in words)

    return {
        "prediction": prediction,
        "mean_word_confidence": sum(
            word["confidence"] for word in words
        ) / len(words),
        "character_weighted_confidence": sum(
            word["confidence"] * len(word["text"]) for word in words
        ) / total_characters,
        "minimum_word_confidence": min(
            word["confidence"] for word in words
        ),
        "words": words
    }


def load_json(path):

    return json.loads(
        path.read_text(encoding="utf-8")
    )


def percentage(value):

    return (
        f"{value:.2%}"
        if value is not None
        else "Unavailable"
    )


# ==========================================================
# MAIN BENCHMARK
# ==========================================================

def main():

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    engine.verify_environment()

    manifest = load_json(MANIFEST_PATH)

    baseline = load_json(BASELINE_PATH)

    paddle = load_json(PADDLE_PATH)

    baseline_results = {
        item["reference_id"]: item
        for item in baseline["results"]
    }

    paddle_results = {
        item["reference_id"]: item
        for item in paddle["results"]
    }

    results = []

    confidence_values = []

    total_char_errors = 0
    total_characters = 0

    total_word_errors = 0
    total_words = 0

    failures = 0

    baseline_matches = 0

    print("=" * 75)

    print("TESSERACT CONFIDENCE BENCHMARK")

    print("=" * 75)

    print("Document: FRA_VAL_001")

    print("Language: French")

    print("Output format: TSV")

    print("Reference regions:", len(manifest["regions"]))

    benchmark_start = perf_counter()

    for region in manifest["regions"]:

        reference_id = region["reference_id"]

        reference = region["reference_text"]

        image_path = (
            INPUT_DIR /
            region["image_file"]
        )

        old = baseline_results[reference_id]

        p = paddle_results[reference_id]

        if (
            reference != old["reference"]
            or reference != p["reference"]
            or region["bbox"] != old["bbox"]
            or region["bbox"] != p["bbox"]
        ):

            raise ValueError(
                f"Reference mismatch: {reference_id}"
            )

        start = perf_counter()

        error_message = None

        try:

            data = recognize_with_confidence(
                image_path
            )

            status = "success"

        except Exception as error:

            data = {
                "prediction": "",
                "mean_word_confidence": None,
                "character_weighted_confidence": None,
                "minimum_word_confidence": None,
                "words": []
            }

            status = "failed"

            error_message = str(error)

            failures += 1

        elapsed = perf_counter() - start

        prediction = data["prediction"]

        confidence = data[
            "character_weighted_confidence"
        ]

        if confidence is not None:

            confidence_values.append(confidence)

        ref = engine.normalize_text(reference)

        pred = engine.normalize_text(prediction)

        old_pred = engine.normalize_text(
            old["prediction"]
        )

        paddle_pred = engine.normalize_text(
            p["prediction"]
        )

        same_as_baseline = (
            pred == old_pred
        )

        baseline_matches += int(
            same_as_baseline
        )

        char_errors = engine.edit_distance(
            ref,
            pred
        )

        word_errors = engine.edit_distance(
            ref.split(),
            pred.split()
        )

        total_char_errors += char_errors

        total_characters += len(ref)

        total_word_errors += word_errors

        total_words += len(ref.split())

        cer = char_errors / max(1, len(ref))

        wer = (
            word_errors /
            max(1, len(ref.split()))
        )

        item = {
            "reference_id": reference_id,

            "reference": reference,

            "image_file": region["image_file"],

            "bbox": region["bbox"],

            "tesseract_prediction": prediction,

            "original_tesseract_prediction":
                old["prediction"],

            "paddle_prediction":
                p["prediction"],

            "tesseract_mean_word_confidence":
                data["mean_word_confidence"],

            "tesseract_weighted_confidence":
                confidence,

            "tesseract_minimum_word_confidence":
                data["minimum_word_confidence"],

            "paddle_confidence":
                p.get("confidence"),

            "tesseract_cer": cer,

            "tesseract_wer": wer,

            "paddle_cer":
                p["normalized_cer"],

            "paddle_wer":
                p["normalized_wer"],

            "same_as_original_tesseract":
                same_as_baseline,

            "models_agree":
                pred == paddle_pred,

            "word_coordinates":
                data["words"],

            "word_coordinate_space":
                "local_reference_crop",

            "status": status,

            "error": error_message,

            "processing_time_seconds":
                elapsed
        }

        results.append(item)

        print("\n" + "=" * 65)

        print(reference_id)

        print("GT:", reference)

        print("Tesseract:", prediction or "[EMPTY]")

        print(
            "Tesseract weighted confidence:",
            percentage(confidence)
        )

        print(
            "Tesseract minimum word confidence:",
            percentage(
                data["minimum_word_confidence"]
            )
        )

        print("PaddleOCR:", p["prediction"])

        print(
            "PaddleOCR confidence:",
            percentage(
                p.get("confidence")
            )
        )

        print(
            "Tesseract CER:",
            percentage(cer)
        )

        print(
            "PaddleOCR CER:",
            percentage(p["normalized_cer"])
        )

        print(
            "Same as original Tesseract:",
            same_as_baseline
        )

        print("Recognized words:", len(data["words"]))

        print("Status:", status)

        if error_message:

            print("Error:", error_message)

    total_time = (
        perf_counter() -
        benchmark_start
    )

    mean_confidence = (
        sum(confidence_values) /
        len(confidence_values)
        if confidence_values else None
    )

    summary = {
        "document_id": "FRA_VAL_001",

        "engine": "tesseract",

        "language": "fra",

        "psm": 7,

        "oem": 1,

        "output_format": "tsv",

        "preprocessing": "none",

        "reference_regions": len(results),

        "reference_characters":
            total_characters,

        "reference_words":
            total_words,

        "normalized_cer": (
            total_char_errors /
            max(1, total_characters)
        ),

        "normalized_wer": (
            total_word_errors /
            max(1, total_words)
        ),

        "mean_region_weighted_confidence":
            mean_confidence,

        "confidence_available_regions":
            len(confidence_values),

        "baseline_prediction_matches":
            baseline_matches,

        "baseline_prediction_changes":
            len(results) - baseline_matches,

        "failed_regions":
            failures,

        "processing_time_seconds":
            total_time,

        "confidence_calibrated": False,

        "confidence_cross_model_comparable": False,

        "human_verified": False,

        "production_approved": False,

        "results": results
    }

    result_path = (
        OUTPUT_DIR /
        "confidence_benchmark.json"
    )

    result_path.write_text(
        json.dumps(
            summary,
            indent=4,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    # Export a readable region-level CSV.

    csv_path = OUTPUT_DIR / "confidence_comparison.csv"

    fields = [
        "reference_id",
        "reference",
        "tesseract_prediction",
        "tesseract_weighted_confidence",
        "tesseract_minimum_word_confidence",
        "tesseract_cer",
        "paddle_prediction",
        "paddle_confidence",
        "paddle_cer",
        "models_agree",
        "same_as_original_tesseract"
    ]

    with csv_path.open(
        "w",
        newline="",
        encoding="utf-8-sig"
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=fields,
            extrasaction="ignore"
        )

        writer.writeheader()

        writer.writerows(results)

    print("\n" + "=" * 75)

    print("TESSERACT CONFIDENCE BENCHMARK COMPLETED")

    print("=" * 75)

    print("Reference regions:", len(results))

    print(
        "Confidence available regions:",
        len(confidence_values)
    )

    print(
        "Mean weighted confidence:",
        percentage(mean_confidence)
    )

    print(
        "Normalized CER:",
        percentage(summary["normalized_cer"])
    )

    print(
        "Normalized WER:",
        percentage(summary["normalized_wer"])
    )

    print(
        "Original prediction matches:",
        baseline_matches
    )

    print(
        "Original prediction changes:",
        len(results) - baseline_matches
    )

    print("Failed regions:", failures)

    print(
        "Processing time:",
        f"{total_time:.2f}s"
    )

    print("Confidence calibrated: False")

    print("Output directory:", OUTPUT_DIR)

    print("=" * 75)


if __name__ == "__main__":

    main()
