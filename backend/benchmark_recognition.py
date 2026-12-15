"""Reusable offline multilingual OCR/HTR benchmark runner.

Input manifest: {"samples": [{"sample_id": str, "image_file": str,
"reference_text": str, "language": "fr|es|it", "text_mode": "printed|handwritten"}]}
The runner checkpoints each sample and resumes only when config, image hash,
and reference hash match. It never alters source samples or selects by truth.
"""
import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

from app.services.ocr.contract import RecognitionRequest
from app.services.ocr.recognition_service import recognition_service

PROJECT = Path(__file__).resolve().parents[1]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def edit_distance(a, b):
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(current[-1] + 1, previous[j] + 1,
                               previous[j - 1] + (ca != cb)))
        previous = current
    return previous[-1]


def score(reference, prediction):
    ref, pred = " ".join(reference.casefold().split()), " ".join(prediction.casefold().split())
    chars = edit_distance(ref, pred)
    words = edit_distance(ref.split(), pred.split())
    return {"character_errors": chars, "reference_characters": len(ref),
            "word_errors": words, "reference_words": len(ref.split()),
            "cer": chars / len(ref) if ref else None,
            "wer": words / len(ref.split()) if ref.split() else None,
            "exact_match": ref == pred}


def run(manifest_path, output_path, engine=None, quality="clear", batch_size=1):
    manifest_path, output_path = Path(manifest_path).resolve(), Path(output_path).resolve()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    samples = manifest.get("samples", manifest.get("regions", []))
    if not samples:
        raise ValueError("Manifest must contain non-empty samples or regions")
    config = {"engine": engine, "quality": quality, "batch_size": batch_size,
              "manifest_sha256": digest(manifest_path)}
    checkpoint = output_path.with_suffix(output_path.suffix + ".checkpoint.json")
    completed = {}
    if checkpoint.is_file():
        saved = json.loads(checkpoint.read_text(encoding="utf-8"))
        if saved.get("config") == config:
            completed = {row["sample_id"]: row for row in saved.get("results", [])}
    results = []
    for item in samples:
        sid = str(item.get("sample_id", item.get("region_id", item.get("id", ""))))
        if not sid:
            raise ValueError("Each sample requires sample_id, region_id, or id")
        image_value = item.get("image_file", item.get("image"))
        if not image_value:
            raise ValueError(f"{sid}: missing image_file")
        image_path = (PROJECT / image_value).resolve() if not Path(image_value).is_absolute() else Path(image_value)
        if not image_path.is_file():
            raise FileNotFoundError(image_path)
        reference = item.get("reference_text", item.get("reference", ""))
        sample_hash = digest(image_path)
        reference_hash = hashlib.sha256(reference.encode("utf-8")).hexdigest()
        prior = completed.get(sid)
        if prior and prior.get("image_sha256") == sample_hash and prior.get("reference_sha256") == reference_hash:
            results.append(prior)
            continue
        language = item.get("language", manifest.get("language", "fr"))
        mode = item.get("text_mode", manifest.get("text_mode", "printed"))
        started = time.perf_counter()
        try:
            result = recognition_service.recognize(RecognitionRequest(
                image_path=image_path, language=language, text_mode=mode,
                engine=engine, model=item.get("model"), batch_size=batch_size), quality=quality)
            row = {"sample_id": sid, "status": result.status, "prediction": result.text,
                   "selected_engine": result.selected_engine, "model_id": result.model_id,
                   "confidence": result.confidence, "review_required": True,
                   "raw_predictions": [p.to_dict() for p in result.raw_predictions],
                   "routing_reason": result.routing_reason, "processing_seconds": result.processing_seconds,
                   **score(reference, result.text)}
        except Exception as exc:
            row = {"sample_id": sid, "status": "failed", "error": str(exc),
                   "prediction": "", "review_required": True, **score(reference, "")}
        row.update(image_sha256=sample_hash, reference_sha256=reference_hash,
                   language=language, text_mode=mode, elapsed_seconds=time.perf_counter() - started)
        results.append(row)
        checkpoint.parent.mkdir(parents=True, exist_ok=True)
        checkpoint.write_text(json.dumps({"config": config, "results": results}, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"{len(results)}/{len(samples)} {sid}: {row['status']}", flush=True)
    refs = sum(r["reference_characters"] for r in results)
    errors = sum(r["character_errors"] for r in results)
    words = sum(r["reference_words"] for r in results)
    word_errors = sum(r["word_errors"] for r in results)
    report = {"config": config, "sample_count": len(results), "results": results,
              "character_errors": errors, "reference_characters": refs,
              "cer": errors / refs if refs else None, "word_errors": word_errors,
              "reference_words": words, "wer": word_errors / words if words else None,
              "failed_samples": sum(r["status"] == "failed" for r in results),
              "all_predictions_require_human_review": True,
              "confidence_is_verified_accuracy": False, "production_approved": False}
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest")
    parser.add_argument("--output", required=True)
    parser.add_argument("--engine", choices=("tesseract", "paddleocr", "kraken"))
    parser.add_argument("--quality", choices=("clear", "degraded"), default="clear")
    parser.add_argument("--batch-size", type=int, default=1)
    args = parser.parse_args()
    if not 1 <= args.batch_size <= 16:
        parser.error("--batch-size must be 1..16")
    run(args.manifest, args.output, args.engine, args.quality, args.batch_size)


if __name__ == "__main__":
    main()
