
import json
import unicodedata

from pathlib import Path
from time import perf_counter

from PIL import Image

import test_kraken_inference as engine


PROJECT_ROOT = Path(__file__).resolve().parent.parent

STORAGE_ROOT = PROJECT_ROOT / "storage"

PAGE_ID = "63c42689-821f-414f-868b-d9678e1b409f"

PAGE_RESULTS = (
    STORAGE_ROOT / "ocr_results" / PAGE_ID
)

INPUT_DIR = PAGE_RESULTS / "benchmark"

OUTPUT_DIR = (
    PAGE_RESULTS / "kraken" / "benchmark"
)

ORIGINAL_RESULT = (
    PAGE_RESULTS /
    "kraken" /
    "recognition" /
    "ocr_result.json"
)


VARIANTS = [
    "grayscale",
    "background_corrected",
    "enhanced",
    "denoised",
    "sharpened"
]


# Manually readable reference text from
# the supplied historical document.
REFERENCES = {
    3: "PROVINCE",
    5: "ARRONDISSEMENT",
    28: "province de Luxembourg, sont comparus"
}


def normalize(text):

    return unicodedata.normalize(
        "NFC", text
    ).strip()


def edit_distance(reference, prediction):

    previous = list(range(len(prediction) + 1))

    for i, char_a in enumerate(reference, 1):

        current = [i]

        for j, char_b in enumerate(prediction, 1):

            current.append(
                min(
                    current[j - 1] + 1,
                    previous[j] + 1,
                    previous[j - 1] +
                    (char_a != char_b)
                )
            )

        previous = current

    return previous[-1]


def evaluate_result(variant, result_path):

    with result_path.open("r", encoding="utf-8") as file:

        result = json.load(file)

    lines = {
        line["line_number"]: line
        for line in result["lines"]
    }

    total_errors = 0
    reference_characters = 0

    reference_results = []

    for number, expected in REFERENCES.items():

        predicted = lines.get(
            number, {}
        ).get("text", "")

        expected = normalize(expected)
        predicted = normalize(predicted)

        errors = edit_distance(
            expected, predicted
        )

        total_errors += errors

        reference_characters += len(expected)

        reference_results.append({
            "line_number": number,
            "expected": expected,
            "predicted": predicted,
            "edit_distance": errors,
            "cer": round(errors / len(expected), 4)
        })

    sample_cer = (
        total_errors / reference_characters
    )

    return {
        "variant": variant,
        "total_lines": result["total_lines"],
        "characters": result["character_count"],
        "average_line_confidence": (
            result["average_line_confidence"]
        ),
        "review_required": (
            result["review_required_lines"]
        ),
        "recognition_time": (
            result["processing_time_seconds"]
        ),
        "sample_cer": round(sample_cer, 4),
        "reference_comparison": reference_results
    }


def main():

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    original_image = engine.INPUT_IMAGE

    original_output = engine.OUTPUT_DIR

    with Image.open(original_image) as image:
        expected_size = image.size

    results = []
    failures = []

    start_time = perf_counter()

    print("=" * 70)
    print("KRAKEN PREPROCESSING BENCHMARK")
    print("=" * 70)

    # Reuse the previously generated original result.
    results.append(
        evaluate_result(
            "original",
            ORIGINAL_RESULT
        )
    )

    for index, variant in enumerate(
        VARIANTS, start=1
    ):

        print("\n" + "=" * 70)

        print(
            f"[{index}/{len(VARIANTS)}] "
            f"Testing: {variant}"
        )

        input_path = (
            INPUT_DIR / variant / "input.png"
        )

        variant_output = OUTPUT_DIR / variant

        try:

            if not input_path.is_file():
                raise FileNotFoundError(input_path)

            with Image.open(input_path) as image:

                if image.size != expected_size:

                    raise ValueError(
                        "Image dimensions do not match "
                        "saved segmentation coordinates"
                    )

            # Reuse existing working inference engine.
            engine.INPUT_IMAGE = input_path

            engine.OUTPUT_DIR = variant_output

            engine.main()

            result_path = (
                variant_output / "ocr_result.json"
            )

            results.append(
                evaluate_result(
                    variant,
                    result_path
                )
            )

        except Exception as error:

            print("Variant failed:", str(error))

            failures.append({
                "variant": variant,
                "error": str(error)
            })

        finally:

            engine.INPUT_IMAGE = original_image

            engine.OUTPUT_DIR = original_output

    # Rank using reference error, not confidence.
    ranked = sorted(
        results,
        key=lambda item: item["sample_cer"]
    )

    summary = {
        "page_id": PAGE_ID,
        "reference_lines": REFERENCES,
        "successful_variants": len(ranked),
        "failed_variants": failures,
        "total_processing_time": round(
            perf_counter() - start_time, 2
        ),
        "results": ranked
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

    print("\n" + "=" * 90)
    print("KRAKEN BENCHMARK RESULTS")
    print("=" * 90)

    print(
        f'{"Variant":<24}'
        f'{"Lines":>7}'
        f'{"Chars":>8}'
        f'{"Confidence":>13}'
        f'{"Sample CER":>13}'
        f'{"Time":>10}'
    )

    print("-" * 90)

    for result in ranked:

        print(
            f'{result["variant"]:<24}'
            f'{result["total_lines"]:>7}'
            f'{result["characters"]:>8}'
            f'{result["average_line_confidence"]:>12.2%}'
            f'{result["sample_cer"]:>12.2%}'
            f'{result["recognition_time"]:>9.2f}s'
        )

    print("\nREFERENCE TEXT COMPARISON")

    for result in ranked:

        print("\nVariant:", result["variant"])

        for reference in result["reference_comparison"]:

            print("Line:", reference["line_number"])

            print("Expected:", reference["expected"])

            print("Predicted:", reference["predicted"])

            print(
                "CER:",
                f'{reference["cer"]:.2%}'
            )

    print("\nBest reference sample result:")
    print(ranked[0]["variant"])

    print("Failed variants:", len(failures))

    print("Output directory:", OUTPUT_DIR)

    print("=" * 90)


if __name__ == "__main__":
    main()
