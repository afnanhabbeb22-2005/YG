"""JSON-lines worker for the existing isolated PaddleOCR environment."""
import json
import argparse
import sys
import time
from pathlib import Path

PROTOCOL_OUT = sys.stdout
sys.stdout = sys.stderr  # Paddle initialization/inference diagnostics must not corrupt JSONL.

import cv2
import numpy as np
import paddle
import paddleocr
from paddleocr import TextDetection, TextRecognition

REC_NAME = "latin_PP-OCRv5_mobile_rec"
DET_NAME = "PP-OCRv5_mobile_det"


def payload_of(result):
    value = getattr(result, "json", result)
    if callable(value):
        value = value()
    if isinstance(value, str):
        value = json.loads(value)
    return value.get("res", value) if isinstance(value, dict) else {}


def load_rec(request, cache):
    key = ("rec", request["rec_model_dir"])
    if key not in cache:
        model_name = request.get("rec_model_name", REC_NAME)
        cache[key] = TextRecognition(model_name=model_name, model_dir=request["rec_model_dir"],
                                     device="cpu", cpu_threads=request.get("cpu_threads", 4), enable_mkldnn=False)
    return cache[key]


def load_det(request, cache):
    key = ("det", request["det_model_dir"])
    if key not in cache:
        cache[key] = TextDetection(model_name=DET_NAME, model_dir=request["det_model_dir"],
                                   device="cpu", cpu_threads=request.get("cpu_threads", 4), enable_mkldnn=False)
    return cache[key]


def recognize(request, cache):
    image_path = request["image"]
    if not request.get("detect", True):
        rec_results = list(load_rec(request, cache).predict(input=image_path, batch_size=1))
        if not rec_results:
            return {"predictions": [], "engine_version": paddleocr.__version__,
                    "paddle_version": paddle.__version__, "detection_used": False}
        rec = payload_of(rec_results[0])
        return {"predictions": [{"text": str(rec.get("rec_text", "")).strip(),
                                 "confidence": float(rec["rec_score"]) if rec.get("rec_score") is not None else None,
                                 "geometry": None, "model_id": request.get("rec_model_name", REC_NAME)}],
                "engine_version": paddleocr.__version__, "paddle_version": paddle.__version__,
                "detection_used": False}

    image = cv2.imread(image_path)
    if image is None:
        raise ValueError(f"Unable to read image: {image_path}")
    h, w = image.shape[:2]
    det_rows = list(load_det(request, cache).predict(input=image_path, batch_size=1))
    det = payload_of(det_rows[0]) if det_rows else {}
    polygons = det.get("dt_polys")
    if polygons is None:
        polygons = det.get("dt_boxes")
    polygons = list(polygons) if polygons is not None else []
    detector_scores = det.get("dt_scores")
    detector_scores = list(detector_scores) if detector_scores is not None else []
    crops, regions = [], []
    for index, poly in enumerate(polygons):
        points = np.asarray(poly, dtype=float).reshape(-1, 2)
        x1, y1 = max(0, int(np.floor(points[:, 0].min()))), max(0, int(np.floor(points[:, 1].min())))
        x2, y2 = min(w, int(np.ceil(points[:, 0].max()))), min(h, int(np.ceil(points[:, 1].max())))
        if x2 <= x1 or y2 <= y1:
            continue
        crops.append(image[y1:y2, x1:x2])
        regions.append({"geometry": [x1, y1, x2, y2],
                        "detected_polygon": points.astype(int).tolist(),
                        "detection_score": float(detector_scores[index]) if index < len(detector_scores) else None})
    if not crops:
        return {"predictions": [], "engine_version": paddleocr.__version__,
                "paddle_version": paddle.__version__, "detection_used": True}
    rec_results = list(load_rec(request, cache).predict(
        input=crops, batch_size=max(1, min(int(request.get("batch_size", 1)), len(crops)))))
    if len(rec_results) != len(crops):
        raise RuntimeError(f"Paddle output count {len(rec_results)} does not match {len(crops)} detected crops")
    predictions = []
    for region, result in zip(regions, rec_results):
        rec = payload_of(result)
        predictions.append({**region, "text": str(rec.get("rec_text", "")).strip(),
                            "confidence": float(rec["rec_score"]) if rec.get("rec_score") is not None else None,
                            "model_id": request.get("rec_model_name", REC_NAME)})
    return {"predictions": predictions, "engine_version": paddleocr.__version__,
            "paddle_version": paddle.__version__, "detection_used": True,
            "detected_regions": len(polygons)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--server", action="store_true")
    parser.add_argument("workdir", type=Path)
    args = parser.parse_args()
    cache = {}
    args.workdir.mkdir(parents=True, exist_ok=True)
    while True:
        if (args.workdir / "stop").exists():
            (args.workdir / "stop").unlink(missing_ok=True)
            break
        requests = sorted(args.workdir.glob("*.request.json"))
        if not requests:
            time.sleep(0.05)
            continue
        for request_path in requests:
            response_path = request_path.with_name(request_path.name.replace(".request.json", ".response.json"))
            try:
                request = json.loads(request_path.read_text(encoding="utf-8"))
                response = recognize(request, cache)
            except Exception as exc:
                response = {"error": f"{type(exc).__name__}: {exc}"}
            temporary = response_path.with_suffix(".tmp")
            temporary.write_text(json.dumps(response, ensure_ascii=False), encoding="utf-8")
            temporary.replace(response_path)
            request_path.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
