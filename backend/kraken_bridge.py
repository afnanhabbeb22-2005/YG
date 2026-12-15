"""WSL-side Kraken worker. Reads one JSON request from stdin, writes one JSON result."""
import json
import sys
from importlib.metadata import version

import torch
from PIL import Image
from kraken import rpred
from kraken.containers import BaselineLine, Segmentation
from kraken.lib import models


def recognize(request, model_cache):
    with open(request["segmentation"], encoding="utf-8") as handle:
        metadata = json.load(handle)
    source_lines = metadata.get("lines") or metadata.get("predicted_lines") or []
    lines = [BaselineLine(id=str(row.get("line_id", row.get("line_number", index))),
                          baseline=[tuple(point) for point in row["baseline"]],
                          boundary=[tuple(point) for point in row["boundary"]])
             for index, row in enumerate(source_lines, 1)
             if row.get("valid_boundary", True) and row.get("boundary")
             and len(row.get("baseline", [])) >= 2]
    if not lines:
        raise ValueError("Segmentation contains no valid baseline lines")
    image = Image.open(request["image"]).convert("RGB")
    segmentation = Segmentation(type="baselines", imagename=request["image"],
                                text_direction="horizontal-lr", lines=lines,
                                regions={}, script_detection=False)
    torch.set_num_threads(4)
    model = model_cache.get(request["model"])
    if model is None:
        model = models.load_any(request["model"], device="cpu")
        model_cache[request["model"]] = model
    records = list(rpred.rpred(model, image, segmentation))
    predictions = []
    line_map = {line.id: line for line in lines}
    for record in records:
        scores = [float(value) for value in (record.confidences or [])]
        line = line_map.get(str(record.id))
        boundary = [[int(x), int(y)] for x, y in ((record.boundary or []) or (line.boundary if line else []))]
        baseline = [[int(x), int(y)] for x, y in (line.baseline if line else [])]
        predictions.append({"text": record.prediction or "",
                            "confidence": sum(scores) / len(scores) if scores else None,
                            "boundary": boundary,
                            "baseline": baseline,
                            "line_id": getattr(record, "id", None)})
    points = [point for row in predictions for point in row["boundary"]]
    geometry = ([min(p[0] for p in points), min(p[1] for p in points),
                 max(p[0] for p in points), max(p[1] for p in points)] if points else None)
    scores = [row["confidence"] for row in predictions if row["confidence"] is not None]
    return {"text": "\n".join(row["text"] for row in predictions),
            "predictions": predictions, "geometry": geometry,
            "confidence": sum(scores) / len(scores) if scores else None,
            "model_id": request["model"], "engine_version": version("kraken")}


def main():
    model_cache = {}
    for line in sys.stdin:
        try:
            result = recognize(json.loads(line), model_cache)
        except Exception as exc:
            result = {"error": f"{type(exc).__name__}: {exc}"}
        print(json.dumps(result, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
