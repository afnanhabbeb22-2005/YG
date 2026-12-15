
import json
import re
import subprocess
import unicodedata

from pathlib import Path
from time import perf_counter


# ==========================================================
# PROJECT CONFIGURATION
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

OUTPUT_DIR = (
    ROOT /
    "results" /
    DOCUMENT_ID /
    "tesseract_printed"
)

MANIFEST_PATH = INPUT_DIR / "region_manifest.json"

TESSERACT_EXE = (
    PROJECT_ROOT /
    "models" /
    "tesseract" /
    "tesseract.exe"
)

TESSDATA_DIR = (
    PROJECT_ROOT /
    "models" /
    "tesseract_best"
)

LANGUAGE = "fra"

PSM = 7

OEM = 1


# ==========================================================
# ENVIRONMENT VERIFICATION
# ==========================================================

def verify_environment():

    if not TESSERACT_EXE.is_file():

        raise FileNotFoundError(
            f"Tesseract not found: {TESSERACT_EXE}"
        )

    if not TESSDATA_DIR.is_dir():

        raise FileNotFoundError(
            f"Model directory not found: {TESSDATA_DIR}"
        )

    language_model = (
        TESSDATA_DIR /
        f"{LANGUAGE}.traineddata"
    )

    if not language_model.is_file():

        raise FileNotFoundError(
            f"Language model not found: {language_model}"
        )

    if not MANIFEST_PATH.is_file():

        raise FileNotFoundError(
            f"Reference manifest not found: {MANIFEST_PATH}"
        )

    print("Tesseract executable: VERIFIED")
    print("Language model directory: VERIFIED")
    print("French language model: VERIFIED")
    print("Reference manifest: VERIFIED")


# ==========================================================
# TEXT NORMALIZATION
# ==========================================================

def normalize_strict(text):

    text = unicodedata.normalize(
        "NFC", text
    )

    return " ".join(text.split())


def normalize_text(text):

    text = normalize_strict(text)

    text = text.replace("’", "'")
    text = text.replace("‘", "'")

    # Remove punctuation except internal
    # apostrophes and hyphens.
    # Preserve accents and letter case.

    text = "".join(
        character
        for character in text
        if not unicodedata.category(
            character
        ).startswith("P")
        or character in ("'", "-")
    )

    text = re.sub(
        r"(?<!\w)['-]|['-](?!\w)",
        "",
        text
    )

    return " ".join(text.split())


# ==========================================================
# LEVENSHTEIN EDIT DISTANCE
# ==========================================================

def edit_distance(a, b):

    previous = list(
        range(len(b) + 1)
    )

    for i, first in enumerate(a, start=1):

        current = [i]

        for j, second in enumerate(b, start=1):

            current.append(
                min(
                    current[j - 1] + 1,
                    previous[j] + 1,
                    previous[j - 1] +
                    int(first != second)
                )
            )

        previous = current

    return previous[-1]


# ==========================================================
# TESSERACT RECOGNITION
# ==========================================================

def recognize(image_path):

    command = [
        str(TESSERACT_EXE),

        str(image_path),

        "stdout",

        "--tessdata-dir",
        str(TESSDATA_DIR),

        "-l",
        LANGUAGE,

        "--oem",
        str(OEM),

        "--psm",
        str(PSM)
    ]

    result = subprocess.run(
        command,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=120
    )

    if result.returncode != 0:

        raise RuntimeError(
            result.stderr.strip()
        )

    return result.stdout.strip()


# ==========================================================
# MAIN BENCHMARK
# ==========================================================

def main():

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    print("=" * 75)
    print("TESSERACT HISTORICAL PRINTED OCR BENCHMARK")
    print("=" * 75)

    verify_environment()

    manifest = json.loads(
        MANIFEST_PATH.read_text(
            encoding="utf-8"
        )
    )

    regions = manifest["regions"]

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

    print("\nBENCHMARK CONFIGURATION")
    print("-" * 75)

    print("Document:", DOCUMENT_ID)

    print("Engine: Tesseract")

    print("Executable:", TESSERACT_EXE)

    print("Model directory:", TESSDATA_DIR)

    print("Language:", LANGUAGE)

    print("OCR engine mode:", OEM)

    print("Page segmentation mode:", PSM)

    print("Reference regions:", len(regions))

    print("Preprocessing: None")

    print("Device: CPU")

    benchmark_start = perf_counter()

    for region in regions:

        reference_id = region[
            "reference_id"
        ]

        reference = region[
            "reference_text"
        ]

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

            prediction = recognize(
                image_path
            )

            status = "success"

        except Exception as error:

            prediction = ""

            status = "failed"

            error_message = str(error)

            failures += 1

        elapsed = perf_counter() - start

        if not prediction.strip():

            empty_predictions += 1

        # Strict comparison

        strict_ref = normalize_strict(
            reference
        )

        strict_pred = normalize_strict(
            prediction
        )

        strict_errors = edit_distance(
            strict_ref,
            strict_pred
        )

        # Punctuation-normalized comparison

        ref = normalize_text(reference)

        pred = normalize_text(prediction)

        char_errors = edit_distance(
            ref,
            pred
        )

        word_errors = edit_distance(
            ref.split(),
            pred.split()
        )

        # Aggregate metrics

        total_strict_errors += strict_errors

        total_strict_chars += len(strict_ref)

        total_char_errors += char_errors

        total_chars += len(ref)

        total_word_errors += word_errors

        total_words += len(ref.split())

        exact_matches += int(ref == pred)

        cer = (
            char_errors /
            max(1, len(ref))
        )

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

        print(f"CER: {cer:.2%}")

        print(f"WER: {wer:.2%}")

        print(f"Time: {elapsed:.2f}s")

        if error_message:

            print("Error:", error_message)

    total_time = (
        perf_counter() -
        benchmark_start
    )

    # ======================================================
    # BENCHMARK SUMMARY
    # ======================================================

    summary = {
        "document_id": DOCUMENT_ID,

        "engine": "tesseract",

        "model_collection": "tesseract_best",

        "language": LANGUAGE,

        "psm": PSM,

        "oem": OEM,

        "device": "cpu",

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

        "processing_time_seconds": total_time,

        "preprocessing": "none",

        "reference_type": "printed_candidate",

        "human_verified": False,

        "full_page_ground_truth": False,

        "training_overlap_verified": False,

        "results": results
    }

    # Save benchmark JSON

    result_path = (
        OUTPUT_DIR /
        "benchmark_result.json"
    )

    result_path.write_text(
        json.dumps(
            summary,
            indent=4,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    # Save original OCR predictions

    raw_text_path = (
        OUTPUT_DIR /
        "raw_text.txt"
    )

    raw_text_path.write_text(
        "\n".join(
            item["reference_id"] + ": " +
            item["prediction"]
            for item in results
        ),
        encoding="utf-8"
    )

    # Save reference comparison

    comparison_path = (
        OUTPUT_DIR /
        "reference_comparison.txt"
    )

    comparison_path.write_text(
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

    # ======================================================
    # FINAL TERMINAL OUTPUT
    # ======================================================

    print("\n" + "=" * 75)

    print(
        "TESSERACT PRINTED OCR BENCHMARK COMPLETED"
    )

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

    print(
        "Processing time:",
        f"{total_time:.2f} seconds"
    )

    print("Output directory:", OUTPUT_DIR)

    print("=" * 75)


if __name__ == "__main__":

    main()
