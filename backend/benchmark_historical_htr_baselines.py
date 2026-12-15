
import json
import re
import warnings
import unicodedata
import xml.etree.ElementTree as ET

from pathlib import Path

import torch

from PIL import Image
from kraken import rpred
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

XML_PATH = (
    DATASET_DIR /
    "sources" /
    "timeus" /
    DOCUMENT_ID /
    "ground_truth.xml"
)

MANIFEST_PATH = (
    DATASET_DIR /
    "line_samples" /
    DOCUMENT_ID /
    "line_manifest.json"
)

PREVIOUS_RESULTS = (
    DATASET_DIR /
    "results" /
    DOCUMENT_ID /
    "historical_htr" /
    "benchmark_summary.json"
)

OUTPUT_DIR = (
    DATASET_DIR /
    "results" /
    DOCUMENT_ID /
    "historical_htr_baselines"
)


def local_name(tag):
    return tag.split("}")[-1]


def parse_points(value):

    # Supports whitespace and comma-separated
    # ALTO coordinate representations.

    values = re.split(
        r"[\s,]+",
        value.strip()
    )

    coordinates = [
        float(item)
        for item in values
        if item
    ]

    if len(coordinates) % 2 != 0:

        raise ValueError(
            "Invalid coordinate sequence"
        )

    return [
        (
            round(coordinates[i]),
            round(coordinates[i + 1])
        )
        for i in range(
            0, len(coordinates), 2
        )
    ]


def load_geometry(image_size):

    root = ET.parse(XML_PATH).getroot()

    geometry = {}

    width, height = image_size

    for element in root.iter():

        if local_name(element.tag) != "TextLine":
            continue

        annotation_id = element.attrib.get("ID")

        if not annotation_id:
            raise ValueError("Missing annotation ID")

        baseline_value = element.attrib.get(
            "BASELINE"
        )

        if not baseline_value:

            raise ValueError(
                f"Missing baseline: {annotation_id}"
            )

        polygon = None

        for child in element:

            if local_name(child.tag) == "Shape":

                for shape in child.iter():

                    if local_name(shape.tag) == "Polygon":

                        polygon = shape.attrib.get(
                            "POINTS"
                        )

                        break

            elif local_name(child.tag) == "Polygon":

                polygon = child.attrib.get(
                    "POINTS"
                )

        if not polygon:

            raise ValueError(
                f"Missing polygon: {annotation_id}"
            )

        baseline = parse_points(
            baseline_value
        )

        boundary = parse_points(
            polygon
        )

        if len(baseline) < 2:

            raise ValueError(
                f"Invalid baseline: {annotation_id}"
            )

        if len(boundary) < 3:

            raise ValueError(
                f"Invalid polygon: {annotation_id}"
            )

        for x, y in baseline + boundary:

            if not (
                0 <= x <= width
                and 0 <= y <= height
            ):

                raise ValueError(
                    f"Out-of-bounds point: "
                    f"{annotation_id}: {(x, y)}"
                )

        if annotation_id in geometry:

            raise ValueError(
                f"Duplicate annotation: "
                f"{annotation_id}"
            )

        geometry[annotation_id] = {
            "baseline": baseline,
            "boundary": boundary
        }

    return geometry


def main():

    torch.set_num_threads(6)

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    with Image.open(IMAGE_PATH) as source:

        image = source.convert("RGB")

    manifest = json.loads(
        MANIFEST_PATH.read_text(
            encoding="utf-8"
        )
    )

    samples = manifest["lines"]

    geometry = load_geometry(image.size)

    sample_map = {
        sample["image"]: sample
        for sample in samples
    }

    for sample in samples:

        annotation_id = sample["annotation_id"]

        if annotation_id not in geometry:

            raise ValueError(
                f"Missing geometry for "
                f"{annotation_id}"
            )

    print("=" * 75)
    print("NATIVE BASELINE HTR BENCHMARK")
    print("=" * 75)

    print("Document:", DOCUMENT_ID)
    print("Image dimensions:", image.size)
    print("Ground-truth lines:", len(samples))
    print("Native geometries:", len(geometry))
    print("Device: CPU")
    print("CPU threads: 6")
    print("Segmentation type: baselines")


    # Replace only the recognition function.
    # Keep the same evaluation metrics.

    def recognize_baseline(model, image_path):

        sample = sample_map[
            Path(image_path).name
        ]

        annotation_id = sample[
            "annotation_id"
        ]

        points = geometry[
            annotation_id
        ]

        segmentation = Segmentation(
            type="baselines",

            imagename=str(IMAGE_PATH),

            text_direction="horizontal-lr",

            lines=[
                BaselineLine(
                    id=annotation_id,

                    baseline=points[
                        "baseline"
                    ],

                    boundary=points[
                        "boundary"
                    ]
                )
            ],

            regions={},

            script_detection=False
        )

        with warnings.catch_warnings(
            record=True
        ) as caught:

            warnings.simplefilter("always")

            records = list(
                rpred.rpred(
                    model,
                    image,
                    segmentation
                )
            )

        if len(records) != 1:

            raise RuntimeError(
                f"Expected one prediction, "
                f"received {len(records)}"
            )

        record = records[0]

        if record.id != annotation_id:

            raise RuntimeError(
                "Prediction annotation ID mismatch"
            )

        prediction = unicodedata.normalize(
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

        messages = list({
            str(item.message)
            for item in caught
        })

        return prediction, confidence, messages


    # Preserve all bounding-box benchmark results.

    engine.OUTPUT_DIR = OUTPUT_DIR

    engine.recognize_line = recognize_baseline

    summaries = []

    for name, model_path in engine.MODEL_PATHS.items():

        summary = engine.benchmark_model(
            name,
            model_path,
            samples
        )

        # Correct the inherited metadata from
        # the previous bounding-box benchmark.

        summary["input_segmentation_type"] = (
            "baselines"
        )

        summary["evaluation_scope"] = (
            "Native published ALTO baselines "
            "and polygons on original page image"
        )

        summary["geometry_source"] = (
            str(XML_PATH)
        )

        summary["automatic_segmentation"] = False

        summary["training_overlap_verified"] = False

        for result in summary["lines"]:

            sample = next(
                item for item in samples
                if item["line_number"]
                == result["line_number"]
            )

            annotation_id = sample[
                "annotation_id"
            ]

            result["annotation_id"] = annotation_id

            result["baseline"] = geometry[
                annotation_id
            ]["baseline"]

            result["boundary"] = geometry[
                annotation_id
            ]["boundary"]

        result_path = (
            OUTPUT_DIR /
            name /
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

        summaries.append(summary)

    (OUTPUT_DIR / "benchmark_summary.json").write_text(
        json.dumps(
            summaries,
            indent=4,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    print("\n" + "=" * 90)
    print("FINAL BASELINE HTR BENCHMARK")
    print("=" * 90)

    print(
        f'{"Model":<16}'
        f'{"Strict CER":>13}'
        f'{"Norm CER":>12}'
        f'{"WER":>12}'
        f'{"Exact":>9}'
        f'{"Failed":>9}'
        f'{"Time":>12}'
    )

    print("-" * 90)

    for item in summaries:

        print(
            f'{item["model"]:<16}'
            f'{item["strict_cer"]:>12.2%}'
            f'{item["normalized_cer"]:>12.2%}'
            f'{item["normalized_wer"]:>12.2%}'
            f'{item["exact_line_matches"]:>9}'
            f'{item["failed_lines"]:>9}'
            f'{item["processing_time_seconds"]:>11.2f}s'
        )

    if PREVIOUS_RESULTS.is_file():

        previous = json.loads(
            PREVIOUS_RESULTS.read_text(
                encoding="utf-8"
            )
        )

        previous_map = {
            item["model"]: item
            for item in previous
        }

        print("\n" + "=" * 75)
        print("BOUNDING BOX VS NATIVE BASELINE")
        print("=" * 75)

        for item in summaries:

            name = item["model"]

            old = previous_map.get(name)

            if old is None:
                continue

            old_cer = old["normalized_cer"]

            new_cer = item["normalized_cer"]

            improvement = old_cer - new_cer

            print("\nModel:", name)

            print(
                "Previous bbox CER:",
                f"{old_cer:.2%}"
            )

            print(
                "Native baseline CER:",
                f"{new_cer:.2%}"
            )

            print(
                "CER improvement:",
                f"{improvement * 100:.2f}",
                "percentage points"
            )

    print("\nOutput directory:", OUTPUT_DIR)

    print("=" * 90)


if __name__ == "__main__":
    main()
