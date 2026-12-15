from pathlib import Path

from app.services.ocr.contract import Prediction, RecognitionRequest, map_geometry
from app.services.ocr.model_router import ModelRouter
from app.services.ocr.recognition_service import RecognitionService
from app.services.ocr.kraken_engine import KrakenEngine
from app.services.ocr.paddle_engine import PaddleEngine
import pytest


def test_provisional_routes_match_saved_benchmark_policy():
    router = ModelRouter()
    assert router.route("fr", "printed", "clear")[0] == "paddleocr"
    assert router.route("fr", "printed", "degraded") == ("tesseract", ["tesseract:fra+frm"])
    assert router.route("es", "printed") == ("tesseract:spa:psm7", ["paddleocr", "tesseract:spa:pad"])
    assert router.route("fr", "handwritten")[0] == "kraken"
    assert router.route("it", "printed")[0] == "paddleocr"
    assert router.route("es", "printed", requested="paddleocr") == ("paddleocr", ["tesseract:spa:psm7", "tesseract:spa:pad"])


def test_empty_prediction_falls_back_and_keeps_provenance():
    service = RecognitionService()

    class FakeTesseract:
        def recognize(self, request, **kwargs):
            return Prediction("tesseract", "", model_id="spa", raw={"primary": True})

    class FakePaddle:
        def recognize(self, request):
            return [Prediction("paddleocr", "texto", 0.77, [2, 3, 20, 12], model_id="local-rec")]

    service.engines["tesseract"] = FakeTesseract()
    service.engines["paddleocr"] = FakePaddle()
    result = service.recognize(RecognitionRequest(Path("unused.png"), "es"))
    assert result.text == "texto"
    assert result.selected_engine == "paddleocr"
    assert len(result.raw_predictions) == 2
    assert result.raw_predictions[0].text == ""
    assert result.routing_reason == "empty_tesseract;empty_or_failed_tesseract_fallback_paddleocr"
    assert result.review_required is True


def test_total_engine_failure_returns_empty_not_fabricated_text():
    service = RecognitionService()

    class Broken:
        def recognize(self, *args, **kwargs):
            raise RuntimeError("unavailable")

    service.engines["tesseract"] = Broken()
    service.engines["paddleocr"] = Broken()
    service._padded_tesseract = lambda request: [Prediction("tesseract", "", error="unavailable")]
    result = service.recognize(RecognitionRequest(Path("unused.png"), "es"))
    assert result.text == ""
    assert result.status == "failed"
    assert result.selected_engine is None
    assert all(pred.text == "" for pred in result.raw_predictions)


def test_crop_geometry_maps_to_source_page_coordinates():
    request = RecognitionRequest(Path("crop.png"), "fr", source_bbox=(100, 200, 500, 400))
    assert map_geometry([10, 20, 110, 70], request, (200, 100)) == [120.0, 240.0, 320.0, 340.0]


def test_default_mccatmus_does_not_silently_claim_non_french_htr():
    request = RecognitionRequest(Path("unused.png"), "es", text_mode="handwritten")
    with pytest.raises(RuntimeError, match="experimental"):
        KrakenEngine().recognize(request)


def test_paddle_model_selection_is_limited_to_bundled_local_assets():
    request = RecognitionRequest(Path("unused.png"), "fr", model="latin_PP-OCRv5_mobile_rec")
    model_name, model_path = PaddleEngine._selected_rec_model(request)
    assert model_name == "latin_PP-OCRv5_mobile_rec"
    assert model_path.is_dir()
    invalid = RecognitionRequest(Path("unused.png"), "fr", model="C:/external/model")
    with pytest.raises(RuntimeError, match="local models directory"):
        PaddleEngine._selected_rec_model(invalid)
