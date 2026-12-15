
import json
import unicodedata

from pathlib import Path
from time import perf_counter

import torch

from PIL import Image
from kraken import rpred
from kraken.lib import models
from kraken.containers import BaselineLine, Segmentation


PROJECT_ROOT = Path(__file__).resolve().parent.parent

STORAGE_ROOT = PROJECT_ROOT / "storage"

PAGE_ID = "63c42689-821f-414f-868b-d9678e1b409f"

MODEL_PATH = (
    PROJECT_ROOT /
    "models" /
    "kraken" /
    "lectaurep" /
    "lectaurep_base.mlmodel"
)

INPUT_IMAGE = (
    STORAGE_ROOT /
    "cropped" /
    PAGE_ID /
    "region_001.png"
)

PAGE_RESULTS = (
    STORAGE_ROOT /
    "ocr_results" /
    PAGE_ID
)

SEGMENTATION_PATH = (
    PAGE_RESULTS /
    "kraken" /
    "segmentation" /
    "segmentation_result.json"
)

OUTPUT_DIR = (
    PAGE_RESULTS /
    "lectaurep" /
    "recognition"
)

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


def main():

    torch.set_num_threads(6)

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    print("=" * 70)
    print("LECTAUREP HISTORICAL FRENCH RECOGNITION")
    print("=" * 70)

    print("Device: CPU")
    print("CPU threads: 6")
    print("Model:", MODEL_PATH.name)

    image = Image.open(
        INPUT_IMAGE
    ).convert("RGB")

    print("Input image size:", image.size)

    # Load the specialized recognition model.

    load_start = perf_counter()

    model = models.load_any(
        str(MODEL_PATH),
        device="cpu"
    )

    load_time = perf_counter() - load_start

    print(
        "Model loading time:",
        round(load_time, 2),
        "seconds"
    )

    # Load existing Kraken segmentation metadata.

    with SEGMENTATION_PATH.open(
        "r", encoding="utf-8"
    ) as file:

        segmentation_data = json.load(file)

    baseline_lines = []

    for index, line in enumerate(
        segmentation_data["lines"],
        start=1
    ):

        baseline_lines.append(
            BaselineLine(
                id=str(
                    line.get("line_id", index)
                ),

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

    print(
        "Existing segmented lines:",
        len(baseline_lines)
    )

    print("\nStarting LECTAUREP inference...\n")

    results = []
    all_character_scores = []

    start = perf_counter()

    predictions = rpred.rpred(
        model,
        image,
        segmentation
    )

    for number, record in enumerate(
        predictions,
        start=1
    ):

        original_text = record.prediction or ""

        text = normalize(original_text)

        scores = [
            float(score)
            for score in record.confidences
        ]

        all_character_scores.extend(scores)

        confidence = (
            sum(scores) / len(scores)
            if scores else 0.0
        )

        result = {
            "line_number": number,
            "line_id": record.id,

            "text": text,
            "original_text": original_text,

            "confidence": confidence,

            "character_confidences": scores,

            "baseline": [
                [int(x), int(y)]
                for x, y in record.baseline
            ],

            "boundary": [
                [int(x), int(y)]
                for x, y in record.boundary
            ],

            "review_required": (
                confidence < 0.80 or not text
            ),

            "requires_verification": True
        }

        results.append(result)

        print(
            f"[{number:03d}] "
            f"[{confidence:.2%}] "
            f"{text or '[EMPTY]'}"
        )

    elapsed = perf_counter() - start

    recognized = [
        line for line in results
        if line["text"]
    ]

    average_line_confidence = (
        sum(
            line["confidence"]
            for line in recognized
        ) / len(recognized)
        if recognized else 0.0
    )

    average_character_confidence = (
        sum(all_character_scores)
        / len(all_character_scores)
        if all_character_scores else 0.0
    )

    # Calculate reference-based CER.

    reference_results = []

    total_errors = 0
    total_reference_characters = 0

    line_map = {
        line["line_number"]: line
        for line in results
    }

    for number, expected in REFERENCES.items():

        prediction = line_map.get(
            number, {}
        ).get("text", "")

        expected = normalize(expected)
        prediction = normalize(prediction)

        errors = edit_distance(
            expected, prediction
        )

        total_errors += errors

        total_reference_characters += len(
            expected
        )

        reference_results.append({
            "line_number": number,
            "reference": expected,
            "prediction": prediction,
            "edit_distance": errors,
            "cer": errors / len(expected)
        })

    sample_cer = (
        total_errors
        / total_reference_characters
    )

    raw_text = "\n".join(
        line["text"]
        for line in results
    )

    output = {
        "page_id": PAGE_ID,
        "engine": "Kraken",
        "model": MODEL_PATH.name,
        "model_type": "historical_htr",
        "device": "cpu",

        "segmented_lines": len(baseline_lines),
        "total_lines": len(results),
        "recognized_lines": len(recognized),

        "empty_lines":
            len(results) - len(recognized),

        "character_count": sum(
            len(line["text"])
            for line in results
        ),

        "average_line_confidence":
            average_line_confidence,

        "average_character_confidence":
            average_character_confidence,

        "review_required_lines": sum(
            line["review_required"]
            for line in results
        ),

        "model_loading_time_seconds":
            round(load_time, 2),

        "processing_time_seconds":
            round(elapsed, 2),

        "sample_cer": sample_cer,

        "reference_characters":
            total_reference_characters,

        "reference_comparison":
            reference_results,

        "requires_verification": True,

        "lines": results,

        "raw_text": raw_text
    }

    (OUTPUT_DIR / "ocr_result.json").write_text(
        json.dumps(
            output,
            indent=4,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    (OUTPUT_DIR / "raw_text.txt").write_text(
        raw_text,
        encoding="utf-8"
    )

    print("\n" + "=" * 70)
    print("LECTAUREP RECOGNITION COMPLETED")
    print("=" * 70)

    print("Segmented lines:", len(baseline_lines))
    print("Recognized lines:", len(recognized))
    print("Empty lines:", output["empty_lines"])
    print("Characters:", output["character_count"])

    print(
        "Average line confidence:",
        f"{average_line_confidence:.2%}"
    )

    print(
        "Average character confidence:",
        f"{average_character_confidence:.2%}"
    )

    print(
        "Lines requiring review:",
        output["review_required_lines"]
    )

    print(
        "Recognition processing time:",
        round(elapsed, 2),
        "seconds"
    )

    print("\nREFERENCE TEXT COMPARISON")
    print("-" * 70)

    for item in reference_results:

        print("\nLine:", item["line_number"])
        print("Expected:", item["reference"])
        print("Predicted:", item["prediction"])
        print("CER:", f'{item["cer"]:.2%}')

    print("\nSAMPLE CER:", f"{sample_cer:.2%}")

    print("\nGenerated files:")
    print(OUTPUT_DIR / "ocr_result.json")
    print(OUTPUT_DIR / "raw_text.txt")

    print("=" * 70)


if __name__ == "__main__":
    main()
