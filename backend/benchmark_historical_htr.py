
import json
import unicodedata
import gc
import warnings

from pathlib import Path
from time import perf_counter

import torch

from PIL import Image

from kraken import rpred
from kraken.lib import models
from kraken.containers import BBoxLine, Segmentation


PROJECT_ROOT = Path(__file__).resolve().parent.parent

DATASET_DIR = (
    PROJECT_ROOT /
    "datasets" /
    "historical_benchmark"
)

DOCUMENT_ID = "FRA_002"

INPUT_DIR = (
    DATASET_DIR /
    "line_samples" /
    DOCUMENT_ID
)

OUTPUT_DIR = (
    DATASET_DIR /
    "results" /
    DOCUMENT_ID /
    "historical_htr"
)

MANIFEST_PATH = INPUT_DIR / "line_manifest.json"

KRAKEN_MODELS = PROJECT_ROOT / "models" / "kraken"

MCCATMUS_FILES = sorted(
    KRAKEN_MODELS.rglob(
        "McCATMuS_nfd_nofix_V1.mlmodel"
    )
)

if len(MCCATMUS_FILES) != 1:

    raise RuntimeError(
        "Expected exactly one McCATMuS model. "
        f"Found: {MCCATMUS_FILES}"
    )


MODEL_PATHS = {
    "mccatmus": MCCATMUS_FILES[0],

    "lectaurep": (
        KRAKEN_MODELS /
        "lectaurep" /
        "lectaurep_base.mlmodel"
    )
}


def normalize(text):

    text = unicodedata.normalize(
        "NFC", text
    )

    text = text.replace("’", "'")
    text = text.replace("‘", "'")

    return " ".join(text.split())


def edit_distance(reference, prediction):

    previous = list(
        range(len(prediction) + 1)
    )

    for i, a in enumerate(reference, 1):

        current = [i]

        for j, b in enumerate(prediction, 1):

            current.append(
                min(
                    previous[j] + 1,
                    current[j - 1] + 1,
                    previous[j - 1] + (a != b)
                )
            )

        previous = current

    return previous[-1]


def recognize_line(model, image_path):

    with Image.open(image_path) as source:

        image = source.convert("RGB")

    # Supply the complete annotated line crop.
    # No automatic page segmentation is performed.

    segmentation = Segmentation(
        type="bbox",

        imagename=str(image_path),

        text_direction="horizontal-lr",

        lines=[
            BBoxLine(
                id=image_path.stem,

                bbox=(
                    0,
                    0,
                    image.width,
                    image.height
                )
            )
        ],

        regions={},

        script_detection=False
    )

    with warnings.catch_warnings(record=True) as caught:

        warnings.simplefilter("always")

        records = list(
            rpred.rpred(
                model,
                image,
                segmentation
            )
        )

    warning_messages = list({
        str(item.message)
        for item in caught
    })

    if len(records) != 1:

        raise RuntimeError(
            f"Expected one prediction, got {len(records)}"
        )

    record = records[0]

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

    return text, confidence, warning_messages


def benchmark_model(name, model_path, samples):

    print("\n" + "=" * 75)

    print("BENCHMARK MODEL:", name.upper())

    print("=" * 75)

    print("Model path:", model_path)

    if not model_path.is_file():
        raise FileNotFoundError(model_path)

    model_output = OUTPUT_DIR / name

    model_output.mkdir(
        parents=True,
        exist_ok=True
    )

    load_start = perf_counter()

    model = models.load_any(
        str(model_path),
        device="cpu"
    )

    load_time = perf_counter() - load_start

    model_seg_type = getattr(
        model, "seg_type", "unknown"
    )

    print("Model loading time:", round(load_time, 2))
    print("Model segmentation type:", model_seg_type)

    results = []
    failures = []
    model_warnings = set()

    total_start = perf_counter()

    for sample in samples:

        number = sample["line_number"]

        reference = sample["ground_truth"]

        image_path = INPUT_DIR / sample["image"]

        start = perf_counter()

        try:

            prediction, confidence, messages = (
                recognize_line(
                    model,
                    image_path
                )
            )

            model_warnings.update(messages)

            status = "success"

        except Exception as error:

            prediction = ""
            confidence = 0.0
            status = "failed"

            failures.append({
                "line_number": number,
                "error": str(error)
            })

            print(
                f"\nLine {number:03d} failed:",
                error
            )

        elapsed = perf_counter() - start

        strict_reference = unicodedata.normalize(
            "NFC", reference
        )

        strict_prediction = unicodedata.normalize(
            "NFC", prediction
        )

        ref = normalize(reference)
        pred = normalize(prediction)

        strict_errors = edit_distance(
            strict_reference,
            strict_prediction
        )

        character_errors = edit_distance(
            ref, pred
        )

        word_errors = edit_distance(
            ref.split(),
            pred.split()
        )

        cer = character_errors / max(
            1, len(ref)
        )

        wer = word_errors / max(
            1, len(ref.split())
        )

        result = {
            "line_number": number,
            "image": sample["image"],
            "bbox": sample["bbox"],

            "status": status,

            "reference": reference,
            "prediction": prediction,

            "confidence": confidence,

            "strict_character_errors":
                strict_errors,

            "strict_reference_characters":
                len(strict_reference),

            "character_errors":
                character_errors,

            "reference_characters":
                len(ref),

            "word_errors":
                word_errors,

            "reference_words":
                len(ref.split()),

            "cer": cer,
            "wer": wer,

            "exact_match": ref == pred,

            "processing_time_seconds":
                round(elapsed, 4)
        }

        results.append(result)

        print(f"\nLINE {number:03d}")

        print("GT :", reference)

        print("HTR:", prediction or "[EMPTY]")

        print(
            f"CER: {cer:.2%} | "
            f"WER: {wer:.2%} | "
            f"Confidence: {confidence:.2%} | "
            f"Time: {elapsed:.2f}s"
        )

    total_time = perf_counter() - total_start

    strict_errors = sum(
        r["strict_character_errors"]
        for r in results
    )

    strict_chars = sum(
        r["strict_reference_characters"]
        for r in results
    )

    character_errors = sum(
        r["character_errors"]
        for r in results
    )

    reference_characters = sum(
        r["reference_characters"]
        for r in results
    )

    word_errors = sum(
        r["word_errors"]
        for r in results
    )

    reference_words = sum(
        r["reference_words"]
        for r in results
    )

    successful = [
        r for r in results
        if r["status"] == "success"
    ]

    summary = {
        "document_id": DOCUMENT_ID,

        "model": name,

        "model_path": str(model_path),

        "model_segmentation_type":
            str(model_seg_type),

        "input_segmentation_type":
            "bbox",

        "total_lines": len(results),

        "successful_lines": len(successful),

        "failed_lines": len(failures),

        "reference_characters":
            reference_characters,

        "reference_words":
            reference_words,

        "strict_cer":
            strict_errors / max(1, strict_chars),

        "normalized_cer":
            character_errors /
            max(1, reference_characters),

        "normalized_wer":
            word_errors /
            max(1, reference_words),

        "exact_line_matches": sum(
            r["exact_match"]
            for r in results
        ),

        "average_line_confidence": (
            sum(
                r["confidence"]
                for r in successful
            ) / len(successful)
            if successful else None
        ),

        "model_loading_time_seconds":
            round(load_time, 2),

        "processing_time_seconds":
            round(total_time, 2),

        "training_overlap_verified": False,

        "evaluation_scope":
            "Published annotated rectangular line crops",

        "warnings":
            sorted(model_warnings),

        "failures": failures,

        "lines": results
    }

    (model_output / "benchmark_result.json").write_text(
        json.dumps(
            summary,
            indent=4,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    (model_output / "raw_text.txt").write_text(
        "\n".join(
            r["prediction"]
            for r in results
        ),
        encoding="utf-8"
    )

    print("\nMODEL SUMMARY")

    print("Model:", name)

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

    print(
        "Exact line matches:",
        summary["exact_line_matches"]
    )

    print("Failed lines:", len(failures))

    print("Time:", round(total_time, 2))

    if model_warnings:

        print("\nMODEL WARNINGS")

        for message in sorted(model_warnings):
            print(message)

    del model

    gc.collect()

    return summary


def main():

    torch.set_num_threads(6)

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    manifest = json.loads(
        MANIFEST_PATH.read_text(
            encoding="utf-8"
        )
    )

    samples = manifest["lines"]

    print("=" * 75)

    print("HISTORICAL HANDWRITING ACCURACY BENCHMARK")

    print("=" * 75)

    print("Document:", DOCUMENT_ID)
    print("Test lines:", len(samples))
    print("Device: CPU")
    print("CPU threads: 6")

    summaries = []

    for name, path in MODEL_PATHS.items():

        summary = benchmark_model(
            name,
            path,
            samples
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

    print("\n" + "=" * 85)

    print("FINAL HISTORICAL HTR BENCHMARK")

    print("=" * 85)

    print(
        f'{"Model":<16}'
        f'{"Strict CER":>13}'
        f'{"Norm CER":>12}'
        f'{"WER":>12}'
        f'{"Exact":>9}'
        f'{"Failed":>9}'
        f'{"Time":>12}'
    )

    print("-" * 85)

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

    print("\nOutput directory:", OUTPUT_DIR)

    print("=" * 85)


if __name__ == "__main__":
    main()
