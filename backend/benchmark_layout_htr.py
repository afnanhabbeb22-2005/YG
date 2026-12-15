
import json

from pathlib import Path

import benchmark_automatic_htr as engine


PROJECT_ROOT = Path(__file__).resolve().parent.parent

DATASET_DIR = (
    PROJECT_ROOT /
    "datasets" /
    "historical_benchmark"
)

DOCUMENT_ID = "FRA_002"

RESULTS_DIR = (
    DATASET_DIR /
    "results" /
    DOCUMENT_ID
)

PREVIOUS_RESULT = (
    RESULTS_DIR /
    "automatic_htr" /
    "benchmark_result.json"
)

NEW_SEGMENTATION = (
    RESULTS_DIR /
    "layout_segmentation" /
    "segmentation_benchmark.json"
)

NEW_OUTPUT = (
    RESULTS_DIR /
    "layout_htr"
)


def load_json(path):

    return json.loads(
        path.read_text(encoding="utf-8")
    )


def main():

    if not NEW_SEGMENTATION.is_file():

        raise FileNotFoundError(
            NEW_SEGMENTATION
        )

    # Reuse existing recognition engine.

    engine.SEGMENTATION_PATH = NEW_SEGMENTATION

    engine.OUTPUT_DIR = NEW_OUTPUT

    print("=" * 75)

    print("LAYOUT-AWARE HISTORICAL HTR BENCHMARK")

    print("=" * 75)

    print("Model: McCATMuS")

    print("Segmentation:", NEW_SEGMENTATION)

    print("Output:", NEW_OUTPUT)

    # Execute the recognition benchmark.

    engine.main()

    new_result_path = (
        NEW_OUTPUT /
        "benchmark_result.json"
    )

    new_result = load_json(new_result_path)

    # Correct the inherited geometry description.

    new_result["geometry_source"] = (
        "Kraken baseline segmentation "
        "with manually selected layout regions"
    )

    new_result["layout_selection"] = "manual"

    new_result["automatic_segmentation"] = True

    new_result["automatic_layout_detection"] = False

    new_result["segmentation_source"] = str(
        NEW_SEGMENTATION
    )

    new_result_path.write_text(
        json.dumps(
            new_result,
            indent=4,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    if not PREVIOUS_RESULT.is_file():

        print("Previous benchmark unavailable")

        return

    old_result = load_json(PREVIOUS_RESULT)

    old_metrics = old_result[
        "all_reference_line_metrics"
    ]

    new_metrics = new_result[
        "all_reference_line_metrics"
    ]

    old_cer = old_metrics["normalized_cer"]

    new_cer = new_metrics["normalized_cer"]

    old_wer = old_metrics["normalized_wer"]

    new_wer = new_metrics["normalized_wer"]

    comparison = {
        "document_id": DOCUMENT_ID,

        "model": "mccatmus",

        "previous_cer": old_cer,

        "layout_cer": new_cer,

        "cer_improvement_percentage_points":
            (old_cer - new_cer) * 100,

        "relative_cer_reduction": (
            (old_cer - new_cer) / old_cer
            if old_cer else None
        ),

        "previous_wer": old_wer,

        "layout_wer": new_wer,

        "previous_matched_lines":
            old_result["matched_lines"],

        "layout_matched_lines":
            new_result["matched_lines"],

        "previous_exact_matches":
            old_metrics["exact_line_matches"],

        "layout_exact_matches":
            new_metrics["exact_line_matches"],

        "previous_combined_time":
            old_result[
                "combined_measured_time_seconds"
            ],

        "layout_combined_time":
            new_result[
                "combined_measured_time_seconds"
            ],

        "training_overlap_verified": False,

        "automatic_layout_detection": False
    }

    (NEW_OUTPUT / "comparison.json").write_text(
        json.dumps(
            comparison,
            indent=4,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    print("\n" + "=" * 75)

    print("LAYOUT HTR COMPARISON")

    print("=" * 75)

    print(
        "Previous all-reference CER:",
        f"{old_cer:.2%}"
    )

    print(
        "Layout all-reference CER:",
        f"{new_cer:.2%}"
    )

    print(
        "CER improvement:",
        f"{(old_cer - new_cer) * 100:.2f}",
        "percentage points"
    )

    print(
        "Previous WER:",
        f"{old_wer:.2%}"
    )

    print(
        "Layout WER:",
        f"{new_wer:.2%}"
    )

    print(
        "Previous matched lines:",
        old_result["matched_lines"]
    )

    print(
        "Layout matched lines:",
        new_result["matched_lines"]
    )

    print(
        "Previous exact matches:",
        old_metrics["exact_line_matches"]
    )

    print(
        "Layout exact matches:",
        new_metrics["exact_line_matches"]
    )

    print(
        "Previous combined time:",
        comparison["previous_combined_time"],
        "seconds"
    )

    print(
        "Layout combined time:",
        comparison["layout_combined_time"],
        "seconds"
    )

    print("\nOutput directory:", NEW_OUTPUT)

    print("=" * 75)


if __name__ == "__main__":
    main()
