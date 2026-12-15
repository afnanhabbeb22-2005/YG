
import json

from pathlib import Path
from time import perf_counter

import torch

from PIL import Image, ImageDraw

from kraken import blla

from shapely.geometry import Polygon

import benchmark_historical_htr_baselines as reference_engine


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

OUTPUT_DIR = (
    DATASET_DIR /
    "results" /
    DOCUMENT_ID /
    "automatic_segmentation"
)

IOU_THRESHOLD = 0.50


def make_polygon(points):

    polygon = Polygon(points)

    if not polygon.is_valid:

        polygon = polygon.buffer(0)

    return polygon


def calculate_iou(a, b):

    if a.is_empty or b.is_empty:

        return 0.0

    if not a.intersects(b):

        return 0.0

    intersection = a.intersection(b).area

    union = a.union(b).area

    return intersection / union if union else 0.0


def main():

    torch.set_num_threads(6)

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    with Image.open(IMAGE_PATH) as source:

        image = source.convert("RGB")

    print("=" * 75)
    print("AUTOMATIC BASELINE SEGMENTATION BENCHMARK")
    print("=" * 75)

    print("Document:", DOCUMENT_ID)
    print("Image size:", image.size)
    print("Device: CPU")
    print("CPU threads: 6")

    # The published geometry is used only
    # for evaluation, not automatic inference.

    ground_truth = reference_engine.load_geometry(
        image.size
    )

    print(
        "Published reference lines:",
        len(ground_truth)
    )

    print("\nStarting automatic segmentation...")

    start = perf_counter()

    segmentation = blla.segment(
        image,
        text_direction="horizontal-lr",
        device="cpu"
    )

    elapsed = perf_counter() - start

    predictions = []

    invalid_lines = []

    for number, line in enumerate(
        segmentation.lines, start=1
    ):

        baseline = [
            [int(x), int(y)]
            for x, y in (line.baseline or [])
        ]

        boundary = [
            [int(x), int(y)]
            for x, y in (line.boundary or [])
        ]

        if len(baseline) < 2 or len(boundary) < 3:

            invalid_lines.append(number)

            continue

        predictions.append({
            "line_number": number,
            "line_id": str(line.id),
            "baseline": baseline,
            "boundary": boundary
        })

    print(
        "Automatically detected lines:",
        len(segmentation.lines)
    )

    print("Valid predicted lines:", len(predictions))
    print("Invalid lines:", len(invalid_lines))

    print(
        "Segmentation time:",
        round(elapsed, 2),
        "seconds"
    )

    # Compare predicted line polygons
    # against published line polygons.

    gt_polygons = {
        key: make_polygon(value["boundary"])
        for key, value in ground_truth.items()
    }

    predicted_polygons = {
        line["line_number"]:
            make_polygon(line["boundary"])
        for line in predictions
    }

    candidates = []

    for annotation_id, gt_polygon in gt_polygons.items():

        for number, pred_polygon in predicted_polygons.items():

            iou = calculate_iou(
                gt_polygon,
                pred_polygon
            )

            if iou >= IOU_THRESHOLD:

                candidates.append({
                    "annotation_id": annotation_id,
                    "predicted_line": number,
                    "polygon_iou": iou
                })

    # Greedy one-to-one matching using
    # highest polygon overlap first.

    candidates.sort(
        key=lambda item: item["polygon_iou"],
        reverse=True
    )

    matched_gt = set()
    matched_predictions = set()

    matches = []

    for candidate in candidates:

        annotation_id = candidate["annotation_id"]
        number = candidate["predicted_line"]

        if annotation_id in matched_gt:

            continue

        if number in matched_predictions:

            continue

        matches.append(candidate)

        matched_gt.add(annotation_id)
        matched_predictions.add(number)

    missing_lines = [
        annotation_id
        for annotation_id in ground_truth
        if annotation_id not in matched_gt
    ]

    unmatched_predictions = [
        line["line_number"]
        for line in predictions
        if line["line_number"]
        not in matched_predictions
    ]

    recall = (
        len(matches) / len(ground_truth)
        if ground_truth else 0.0
    )

    mean_iou = (
        sum(
            item["polygon_iou"]
            for item in matches
        ) / len(matches)
        if matches else 0.0
    )

    # Create a visual comparison overlay.
    preview = image.copy()

    draw = ImageDraw.Draw(preview)

    for annotation_id, geometry in ground_truth.items():

        draw.polygon(
            [tuple(p) for p in geometry["boundary"]],
            outline=(0, 210, 0),
            width=4
        )

    for line in predictions:

        number = line["line_number"]

        color = (
            (0, 140, 255)
            if number in matched_predictions
            else (255, 120, 0)
        )

        draw.polygon(
            [tuple(p) for p in line["boundary"]],
            outline=color,
            width=3
        )

        draw.line(
            [tuple(p) for p in line["baseline"]],
            fill=(255, 0, 0),
            width=3
        )

    preview.thumbnail(
        (2400, 2400),
        Image.Resampling.LANCZOS
    )

    preview.save(
        OUTPUT_DIR / "segmentation_comparison.png"
    )

    summary = {
        "document_id": DOCUMENT_ID,

        "image_size": list(image.size),

        "reference_lines": len(ground_truth),

        "detected_lines": len(segmentation.lines),

        "valid_predicted_lines": len(predictions),

        "invalid_lines": invalid_lines,

        "matched_lines": len(matches),

        "missing_reference_lines": missing_lines,

        "unmatched_predicted_lines":
            unmatched_predictions,

        "iou_threshold": IOU_THRESHOLD,

        "annotated_line_recall": recall,

        "mean_matched_polygon_iou": mean_iou,

        "segmentation_time_seconds":
            round(elapsed, 2),

        "matching_method":
            "greedy_one_to_one_polygon_iou",

        "annotation_coverage": "partial_page",

        "training_overlap_verified": False,

        "matches": matches,

        "predicted_lines": predictions
    }

    (OUTPUT_DIR / "segmentation_benchmark.json").write_text(
        json.dumps(
            summary,
            indent=4,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    print("\nMATCHED REFERENCE LINES")
    print("-" * 75)

    for match in matches:

        print(
            match["annotation_id"],
            "-> Predicted line",
            match["predicted_line"],
            "| IoU:",
            f'{match["polygon_iou"]:.2%}'
        )

    print("\n" + "=" * 75)
    print("AUTOMATIC SEGMENTATION BENCHMARK COMPLETED")
    print("=" * 75)

    print("Reference lines:", len(ground_truth))

    print(
        "Automatically detected lines:",
        len(segmentation.lines)
    )

    print("Matched lines:", len(matches))

    print("Missing reference lines:", len(missing_lines))

    print(
        "Unmatched predicted lines:",
        len(unmatched_predictions)
    )

    print(
        "Annotated line recall:",
        f"{recall:.2%}"
    )

    print(
        "Mean matched polygon IoU:",
        f"{mean_iou:.2%}"
    )

    print(
        "Segmentation time:",
        round(elapsed, 2),
        "seconds"
    )

    print("Missing annotation IDs:", missing_lines)

    print("Output directory:", OUTPUT_DIR)

    print("=" * 75)


if __name__ == "__main__":
    main()
