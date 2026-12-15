
import json

from pathlib import Path

import benchmark_tesseract_printed as engine


PROJECT_ROOT = Path(__file__).resolve().parent.parent

RESULTS_DIR = (
    PROJECT_ROOT /
    "datasets" /
    "historical_benchmark" /
    "independent_validation" /
    "results" /
    "FRA_VAL_001"
)

TESSERACT_PATH = (
    RESULTS_DIR /
    "tesseract_printed" /
    "benchmark_result.json"
)

PADDLE_PATH = (
    RESULTS_DIR /
    "paddle_printed" /
    "benchmark_result.json"
)

OUTPUT_DIR = RESULTS_DIR / "ocr_ensemble"


def load_json(path):

    return json.loads(
        path.read_text(encoding="utf-8")
    )


def main():

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    tess = load_json(TESSERACT_PATH)

    paddle = load_json(PADDLE_PATH)

    tess_results = {
        item["reference_id"]: item
        for item in tess["results"]
    }

    paddle_results = {
        item["reference_id"]: item
        for item in paddle["results"]
    }

    if set(tess_results) != set(paddle_results):

        raise ValueError(
            "Reference region IDs do not match"
        )

    print("=" * 75)
    print("MULTI-MODEL OCR ORACLE BENCHMARK")
    print("=" * 75)

    print("Document: FRA_VAL_001")
    print("Models: Tesseract + PaddleOCR")
    print("Selection: Ground-truth oracle")
    print("Deployable selector: False")

    results = []

    total_char_errors = 0
    total_word_errors = 0

    total_chars = 0
    total_words = 0

    tess_wins = 0
    paddle_wins = 0
    ties = 0

    exact_matches = 0

    agreement_count = 0

    for reference_id in sorted(tess_results):

        t = tess_results[reference_id]

        p = paddle_results[reference_id]

        if (
            t["reference"] != p["reference"]
            or t["bbox"] != p["bbox"]
        ):

            raise ValueError(
                f"Input mismatch: {reference_id}"
            )

        reference = engine.normalize_text(
            t["reference"]
        )

        tess_text = engine.normalize_text(
            t["prediction"]
        )

        paddle_text = engine.normalize_text(
            p["prediction"]
        )

        tess_errors = engine.edit_distance(
            reference,
            tess_text
        )

        paddle_errors = engine.edit_distance(
            reference,
            paddle_text
        )

        if tess_errors < paddle_errors:

            winner = "tesseract"

            selected = tess_text

            tess_wins += 1

        elif paddle_errors < tess_errors:

            winner = "paddleocr"

            selected = paddle_text

            paddle_wins += 1

        else:

            winner = "tie"

            selected = tess_text

            ties += 1

        agreement = tess_text == paddle_text

        agreement_count += int(agreement)

        char_errors = engine.edit_distance(
            reference,
            selected
        )

        word_errors = engine.edit_distance(
            reference.split(),
            selected.split()
        )

        total_char_errors += char_errors

        total_word_errors += word_errors

        total_chars += len(reference)

        total_words += len(reference.split())

        exact_matches += int(
            selected == reference
        )

        result = {
            "reference_id": reference_id,

            "reference": t["reference"],

            "tesseract_prediction":
                t["prediction"],

            "paddle_prediction":
                p["prediction"],

            "paddle_confidence":
                p.get("confidence"),

            "tesseract_character_errors":
                tess_errors,

            "paddle_character_errors":
                paddle_errors,

            "models_agree": agreement,

            "oracle_winner": winner,

            "oracle_prediction": selected,

            "oracle_cer": (
                char_errors /
                max(1, len(reference))
            ),

            "oracle_wer": (
                word_errors /
                max(1, len(reference.split()))
            ),

            "requires_review": not agreement
        }

        results.append(result)

        print("\n" + reference_id)

        print("GT       :", t["reference"])

        print("Tesseract:", t["prediction"])

        print("PaddleOCR:", p["prediction"])

        print("Winner   :", winner)

        print("Oracle   :", selected)

        print(
            "Oracle CER:",
            f'{result["oracle_cer"]:.2%}'
        )

        print("Models agree:", agreement)

    oracle_cer = (
        total_char_errors /
        max(1, total_chars)
    )

    oracle_wer = (
        total_word_errors /
        max(1, total_words)
    )

    tess_cer = tess["normalized_cer"]

    paddle_cer = paddle["normalized_cer"]

    relative_improvement = (
        (tess_cer - oracle_cer) / tess_cer
        if tess_cer else None
    )

    summary = {
        "document_id": "FRA_VAL_001",

        "evaluation_type":
            "ground_truth_oracle_selection",

        "deployable_selector": False,

        "reference_inputs_match": True,

        "reference_regions": len(results),

        "reference_characters": total_chars,

        "reference_words": total_words,

        "tesseract_cer": tess_cer,

        "paddleocr_cer": paddle_cer,

        "oracle_cer": oracle_cer,

        "oracle_wer": oracle_wer,

        "oracle_character_errors":
            total_char_errors,

        "oracle_word_errors":
            total_word_errors,

        "oracle_exact_matches":
            exact_matches,

        "tesseract_wins": tess_wins,

        "paddleocr_wins": paddle_wins,

        "ties": ties,

        "model_agreement_count":
            agreement_count,

        "model_disagreement_count":
            len(results) - agreement_count,

        "relative_improvement_over_tesseract":
            relative_improvement,

        "human_verified": False,

        "production_approved": False,

        "results": results
    }

    output_path = (
        OUTPUT_DIR /
        "oracle_benchmark.json"
    )

    output_path.write_text(
        json.dumps(
            summary,
            indent=4,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    (OUTPUT_DIR / "oracle_text.txt").write_text(
        "\n".join(
            item["reference_id"] +
            ": " +
            item["oracle_prediction"]
            for item in results
        ),
        encoding="utf-8"
    )

    print("\n" + "=" * 75)
    print("MULTI-MODEL ORACLE BENCHMARK COMPLETED")
    print("=" * 75)

    print("Reference regions:", len(results))

    print("Tesseract wins:", tess_wins)

    print("PaddleOCR wins:", paddle_wins)

    print("Ties:", ties)

    print("Models agree:", agreement_count)

    print(
        "Models disagree:",
        len(results) - agreement_count
    )

    print("Tesseract CER:", f"{tess_cer:.2%}")

    print("PaddleOCR CER:", f"{paddle_cer:.2%}")

    print("Oracle CER:", f"{oracle_cer:.2%}")

    print("Oracle WER:", f"{oracle_wer:.2%}")

    print("Oracle exact matches:", exact_matches)

    if relative_improvement is not None:

        print(
            "Relative CER improvement:",
            f"{relative_improvement:.2%}"
        )

    print("Deployable selector: False")

    print("Output:", output_path)

    print("=" * 75)


if __name__ == "__main__":

    main()
