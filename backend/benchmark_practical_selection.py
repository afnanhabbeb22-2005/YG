
import json
from pathlib import Path

import benchmark_tesseract_printed as engine


RESULTS_DIR = engine.OUTPUT_DIR.parent

INPUT_PATH = (
    RESULTS_DIR /
    "tesseract_confidence" /
    "confidence_benchmark.json"
)

OUTPUT_DIR = RESULTS_DIR / "practical_selection"


def normalize(text):
    return engine.normalize_text(text)


def evaluate(pairs):

    char_errors = 0
    word_errors = 0
    characters = 0
    words = 0
    exact_matches = 0

    for reference, prediction in pairs:

        ref = normalize(reference)
        pred = normalize(prediction)

        char_errors += engine.edit_distance(
            ref, pred
        )

        word_errors += engine.edit_distance(
            ref.split(), pred.split()
        )

        characters += len(ref)
        words += len(ref.split())

        exact_matches += int(ref == pred)

    return {
        "regions": len(pairs),

        "character_errors": char_errors,

        "word_errors": word_errors,

        "reference_characters": characters,

        "reference_words": words,

        "normalized_cer": (
            char_errors / characters
            if characters else None
        ),

        "normalized_wer": (
            word_errors / words
            if words else None
        ),

        "exact_matches": exact_matches
    }


def select_candidate(item):

    # This function does NOT use ground truth.

    tesseract = item["tesseract_prediction"]

    paddle = item["paddle_prediction"]

    t_conf = item["tesseract_weighted_confidence"]

    p_conf = item["paddle_confidence"]

    agreement = (
        bool(normalize(tesseract))
        and normalize(tesseract) == normalize(paddle)
    )

    # Experimental highest-confidence selection.
    # Scores are not calibrated across models.

    if (
        p_conf is not None
        and (
            t_conf is None
            or p_conf > t_conf
        )
    ):
        selected = paddle
        selected_engine = "paddleocr"

    else:
        selected = tesseract
        selected_engine = "tesseract"

    return {
        "reference_id": item["reference_id"],

        "bbox": item["bbox"],

        "tesseract_prediction": tesseract,

        "paddle_prediction": paddle,

        "tesseract_confidence": t_conf,

        "paddle_confidence": p_conf,

        "models_agree": agreement,

        "experimental_prediction": selected,

        "experimental_selected_engine":
            selected_engine,

        "consensus_candidate": (
            tesseract if agreement else None
        ),

        "requires_disagreement_review":
            not agreement,

        "review_status": "unverified",

        "human_verified": False,

        "word_coordinates":
            item["word_coordinates"]
    }


def print_metrics(name, metrics):

    print("\n" + name)

    print("-" * 65)

    print("Evaluated regions:", metrics["regions"])

    cer = metrics["normalized_cer"]
    wer = metrics["normalized_wer"]

    print(
        "Normalized CER:",
        f"{cer:.2%}" if cer is not None else "N/A"
    )

    print(
        "Normalized WER:",
        f"{wer:.2%}" if wer is not None else "N/A"
    )

    print(
        "Character errors:",
        metrics["character_errors"]
    )

    print(
        "Exact matches:",
        metrics["exact_matches"]
    )


def main():

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    data = json.loads(
        INPUT_PATH.read_text(encoding="utf-8")
    )

    if data["failed_regions"] != 0:

        raise RuntimeError(
            "Confidence benchmark contains failures"
        )

    if (
        data["baseline_prediction_changes"] != 0
    ):

        raise RuntimeError(
            "Original predictions have changed"
        )

    rows = data["results"]

    candidates = []

    tess_pairs = []
    paddle_pairs = []
    confidence_pairs = []
    consensus_pairs = []

    selected_counts = {
        "tesseract": 0,
        "paddleocr": 0
    }

    print("=" * 75)
    print("PRACTICAL MULTI-MODEL OCR SELECTION")
    print("=" * 75)

    for item in rows:

        # First generate the candidate without GT.

        candidate = select_candidate(item)

        candidates.append(candidate)

        # Ground truth is used only for evaluation.

        reference = item["reference"]

        tess_pairs.append((
            reference,
            candidate["tesseract_prediction"]
        ))

        paddle_pairs.append((
            reference,
            candidate["paddle_prediction"]
        ))

        confidence_pairs.append((
            reference,
            candidate["experimental_prediction"]
        ))

        selected_counts[
            candidate["experimental_selected_engine"]
        ] += 1

        if candidate["models_agree"]:

            consensus_pairs.append((
                reference,
                candidate["consensus_candidate"]
            ))

        print("\n" + candidate["reference_id"])

        print("GT:", reference)

        print(
            "Tesseract:",
            candidate["tesseract_prediction"]
        )

        print(
            "PaddleOCR:",
            candidate["paddle_prediction"]
        )

        print(
            "Highest-confidence selection:",
            candidate["experimental_selected_engine"]
        )

        print(
            "Selected text:",
            candidate["experimental_prediction"]
        )

        print(
            "Models agree:",
            candidate["models_agree"]
        )

        print(
            "Requires disagreement review:",
            candidate["requires_disagreement_review"]
        )

    tess_metrics = evaluate(tess_pairs)

    paddle_metrics = evaluate(paddle_pairs)

    confidence_metrics = evaluate(confidence_pairs)

    consensus_metrics = evaluate(consensus_pairs)

    total = len(rows)

    agreement_count = len(consensus_pairs)

    disagreement_count = total - agreement_count

    summary = {
        "document_id": "FRA_VAL_001",

        "reference_regions": total,

        "selection_uses_ground_truth": False,

        "evaluation_uses_ground_truth": True,

        "tesseract_baseline": tess_metrics,

        "paddleocr_baseline": paddle_metrics,

        "highest_confidence_selection":
            confidence_metrics,

        "highest_confidence_selected_counts":
            selected_counts,

        "consensus_subset": consensus_metrics,

        "agreement_regions": agreement_count,

        "disagreement_regions": disagreement_count,

        "consensus_coverage": (
            agreement_count / total
            if total else 0
        ),

        "disagreement_review_rate": (
            disagreement_count / total
            if total else 0
        ),

        "confidence_calibrated": False,

        "independent_validation": False,

        "production_approved": False
    }

    (OUTPUT_DIR / "selection_benchmark.json").write_text(
        json.dumps(
            summary,
            ensure_ascii=False,
            indent=4
        ),
        encoding="utf-8"
    )

    # Recognition evidence without ground truth.

    (OUTPUT_DIR / "recognition_candidates.json").write_text(
        json.dumps(
            candidates,
            ensure_ascii=False,
            indent=4
        ),
        encoding="utf-8"
    )

    review_queue = [
        item for item in candidates
        if item["requires_disagreement_review"]
    ]

    (OUTPUT_DIR / "review_queue.json").write_text(
        json.dumps(
            review_queue,
            ensure_ascii=False,
            indent=4
        ),
        encoding="utf-8"
    )

    print("\n" + "=" * 75)
    print("PRACTICAL SELECTION BENCHMARK COMPLETED")
    print("=" * 75)

    print_metrics(
        "TESSERACT BASELINE",
        tess_metrics
    )

    print_metrics(
        "PADDLEOCR BASELINE",
        paddle_metrics
    )

    print_metrics(
        "HIGHEST CONFIDENCE SELECTION",
        confidence_metrics
    )

    print_metrics(
        "MODEL CONSENSUS SUBSET",
        consensus_metrics
    )

    print("\n" + "=" * 75)

    print("Total regions:", total)

    print(
        "Tesseract selections:",
        selected_counts["tesseract"]
    )

    print(
        "PaddleOCR selections:",
        selected_counts["paddleocr"]
    )

    print("Agreement regions:", agreement_count)

    print(
        "Disagreement regions:",
        disagreement_count
    )

    print(
        "Consensus coverage:",
        f'{summary["consensus_coverage"]:.2%}'
    )

    print(
        "Disagreement review rate:",
        f'{summary["disagreement_review_rate"]:.2%}'
    )

    print("Confidence calibrated: False")

    print("Production approved: False")

    print("Output directory:", OUTPUT_DIR)

    print("=" * 75)


if __name__ == "__main__":
    main()
