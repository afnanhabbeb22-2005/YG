
import json
import unicodedata

from pathlib import Path
from time import perf_counter

import torch

from PIL import Image

from kraken import rpred
from kraken.lib import models
from kraken.containers import BaselineLine, Segmentation

import benchmark_historical_htr as engine


PROJECT_ROOT = Path(__file__).resolve().parent.parent

DATASET_DIR = (
    PROJECT_ROOT /
    "datasets" /
    "historical_benchmark"
)

DOCUMENT_ID = "FRA_002"

IMAGE_PATH = (
    DATASET_DIR /
    "images" /
    f"{DOCUMENT_ID}.png"
)

MANIFEST_PATH = (
    DATASET_DIR /
    "line_samples" /
    DOCUMENT_ID /
    "line_manifest.json"
)

SEGMENTATION_PATH = (
    DATASET_DIR /
    "results" /
    DOCUMENT_ID /
    "automatic_segmentation" /
    "segmentation_benchmark.json"
)

OUTPUT_DIR = (
    DATASET_DIR /
    "results" /
    DOCUMENT_ID /
    "automatic_htr"
)

MODEL_PATH = engine.MODEL_PATHS["mccatmus"]


def load_json(path):

    return json.loads(
        path.read_text(encoding="utf-8")
    )


def calculate_metrics(results):

    char_errors = 0
    ref_chars = 0

    word_errors = 0
    ref_words = 0

    strict_errors = 0
    strict_chars = 0

    exact_matches = 0

    for item in results:

        reference = item["reference"]
        prediction = item["prediction"]

        strict_ref = unicodedata.normalize(
            "NFC", reference
        )

        strict_pred = unicodedata.normalize(
            "NFC", prediction
        )

        ref = engine.normalize(reference)
        pred = engine.normalize(prediction)

        strict_errors += engine.edit_distance(
            strict_ref, strict_pred
        )

        strict_chars += len(strict_ref)

        char_errors += engine.edit_distance(
            ref, pred
        )

        ref_chars += len(ref)

        word_errors += engine.edit_distance(
            ref.split(),
            pred.split()
        )

        ref_words += len(ref.split())

        exact_matches += int(ref == pred)

    return {
        "lines": len(results),

        "reference_characters": ref_chars,

        "reference_words": ref_words,

        "strict_cer":
            strict_errors / max(1, strict_chars),

        "normalized_cer":
            char_errors / max(1, ref_chars),

        "normalized_wer":
            word_errors / max(1, ref_words),

        "exact_line_matches": exact_matches
    }


def main():

    torch.set_num_threads(6)

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    segmentation_data = load_json(
        SEGMENTATION_PATH
    )

    manifest = load_json(
        MANIFEST_PATH
    )

    with Image.open(IMAGE_PATH) as source:

        image = source.convert("RGB")

    if list(image.size) != segmentation_data["image_size"]:

        raise ValueError(
            "Image and segmentation dimensions differ"
        )

    predicted_lines = segmentation_data[
        "predicted_lines"
    ]

    samples = manifest["lines"]

    matches = {
        item["annotation_id"]: item
        for item in segmentation_data["matches"]
    }

    print("=" * 75)
    print("AUTOMATIC HISTORICAL HTR BENCHMARK")
    print("=" * 75)

    print("Document:", DOCUMENT_ID)
    print("Model: McCATMuS")
    print("Device: CPU")
    print("CPU threads: 6")
    print("Image dimensions:", image.size)
    print("Automatic baselines:", len(predicted_lines))
    print("Reference lines:", len(samples))

    start = perf_counter()

    model = models.load_any(
        str(MODEL_PATH),
        device="cpu"
    )

    load_time = perf_counter() - start

    print(
        "Model loading time:",
        round(load_time, 2),
        "seconds"
    )

    predictions = {}
    failures = []

    recognition_start = perf_counter()

    # Recognize every automatically detected line.
    # Ground-truth geometry is not used for inference.

    for line in predicted_lines:

        number = line["line_number"]

        baseline = [
            tuple(point)
            for point in line["baseline"]
        ]

        boundary = [
            tuple(point)
            for point in line["boundary"]
        ]

        segmentation = Segmentation(
            type="baselines",

            imagename=str(IMAGE_PATH),

            text_direction="horizontal-lr",

            lines=[
                BaselineLine(
                    id=line["line_id"],
                    baseline=baseline,
                    boundary=boundary
                )
            ],

            regions={},

            script_detection=False
        )

        line_start = perf_counter()

        try:

            records = list(
                rpred.rpred(
                    model,
                    image,
                    segmentation
                )
            )

            if len(records) != 1:

                raise RuntimeError(
                    "Unexpected prediction count"
                )

            record = records[0]

            if record.id != line["line_id"]:

                raise RuntimeError(
                    "Prediction line ID mismatch"
                )

            text = unicodedata.normalize(
                "NFC",
                record.prediction or ""
            ).strip()

            scores = [
                float(score)
                for score in record.confidences
            ]

            confidence = (
                sum(scores) / len(scores)
                if scores else 0.0
            )

            status = "success"

        except Exception as error:

            text = ""
            confidence = 0.0
            status = "failed"

            failures.append({
                "line_number": number,
                "error": str(error)
            })

        elapsed = perf_counter() - line_start

        predictions[number] = {
            "predicted_line": number,

            "line_id": line["line_id"],

            "prediction": text,

            "confidence": confidence,

            "status": status,

            "baseline": line["baseline"],

            "boundary": line["boundary"],

            "processing_time_seconds": elapsed
        }

        print(
            f"[{number:03d}] "
            f"[{confidence:.2%}] "
            f"{text or '[EMPTY]'}"
        )

    recognition_time = (
        perf_counter() - recognition_start
    )

    # Ground truth is used only for evaluation.

    evaluation = []

    print("\n" + "=" * 75)
    print("GROUND-TRUTH COMPARISON")
    print("=" * 75)

    for sample in samples:

        annotation_id = sample["annotation_id"]

        reference = sample["ground_truth"]

        match = matches.get(annotation_id)

        if match is not None:

            number = match["predicted_line"]

            result = predictions[number]

            prediction = result["prediction"]

            confidence = result["confidence"]

            status = result["status"]

            iou = match["polygon_iou"]

        else:

            number = None

            prediction = ""

            confidence = None

            status = "unmatched"

            iou = None

        ref = engine.normalize(reference)

        pred = engine.normalize(prediction)

        cer = (
            engine.edit_distance(ref, pred)
            / max(1, len(ref))
        )

        wer = (
            engine.edit_distance(
                ref.split(),
                pred.split()
            )
            / max(1, len(ref.split()))
        )

        item = {
            "reference_line": sample["line_number"],

            "annotation_id": annotation_id,

            "predicted_line": number,

            "status": status,

            "reference": reference,

            "prediction": prediction,

            "confidence": confidence,

            "polygon_iou": iou,

            "cer": cer,

            "wer": wer
        }

        evaluation.append(item)

        print(
            f'\nLINE {sample["line_number"]:03d}'
        )

        print("Status:", status)

        print("GT :", reference)

        print("HTR:", prediction or "[MISSING]")

        print(
            f"CER: {cer:.2%} | "
            f"WER: {wer:.2%}"
        )

    matched_results = [
        item for item in evaluation
        if item["predicted_line"] is not None
    ]

    matched_metrics = calculate_metrics(
        matched_results
    )

    coverage_metrics = calculate_metrics(
        evaluation
    )

    segmentation_time = segmentation_data[
        "segmentation_time_seconds"
    ]

    summary = {
        "document_id": DOCUMENT_ID,

        "model": "mccatmus",

        "geometry_source":
            "Automatic Kraken segmentation",

        "reference_lines": len(samples),

        "detected_lines": len(predicted_lines),

        "matched_lines": len(matched_results),

        "unmatched_reference_lines":
            len(samples) - len(matched_results),

        "recognition_failures": len(failures),

        "matched_line_metrics": matched_metrics,

        "all_reference_line_metrics":
            coverage_metrics,

        "segmentation_time_seconds":
            segmentation_time,

        "model_loading_time_seconds":
            round(load_time, 2),

        "recognition_time_seconds":
            round(recognition_time, 2),

        "combined_measured_time_seconds":
            round(
                segmentation_time +
                load_time +
                recognition_time,
                2
            ),

        "annotation_coverage": "partial_page",

        "training_overlap_verified": False,

        "reading_order_verified": False,

        "failures": failures,

        "evaluation": evaluation,

        "all_predictions": list(
            predictions.values()
        )
    }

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
            item["prediction"]
            for item in predictions.values()
        ),
        encoding="utf-8"
    )

    (OUTPUT_DIR / "reference_aligned_text.txt").write_text(
        "\n".join(
            item["prediction"]
            if item["prediction"]
            else "[MISSING]"
            for item in evaluation
        ),
        encoding="utf-8"
    )

    print("\n" + "=" * 75)
    print("AUTOMATIC HTR BENCHMARK COMPLETED")
    print("=" * 75)

    print("Reference lines:", len(samples))

    print("Detected lines:", len(predicted_lines))

    print("Matched lines:", len(matched_results))

    print(
        "Unmatched reference lines:",
        len(samples) - len(matched_results)
    )

    print("Recognition failures:", len(failures))

    print(
        "Matched-line CER:",
        f'{matched_metrics["normalized_cer"]:.2%}'
    )

    print(
        "Matched-line WER:",
        f'{matched_metrics["normalized_wer"]:.2%}'
    )

    print(
        "All-reference CER:",
        f'{coverage_metrics["normalized_cer"]:.2%}'
    )

    print(
        "All-reference WER:",
        f'{coverage_metrics["normalized_wer"]:.2%}'
    )

    print(
        "Exact line matches:",
        coverage_metrics["exact_line_matches"]
    )

    print(
        "Recognition time:",
        round(recognition_time, 2),
        "seconds"
    )

    print(
        "Combined measured time:",
        summary["combined_measured_time_seconds"],
        "seconds"
    )

    print("Output directory:", OUTPUT_DIR)

    print("=" * 75)


if __name__ == "__main__":
    main()
