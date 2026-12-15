from app.services.ocr.model_router import model_router
from app.services.ocr.comparison_service import recognition_comparison_service
from app.services.evaluation import character_error_rate, word_error_rate, field_metrics


def test_profile_routing_is_explicit_and_conservative():
    primary, fallbacks = model_router.route(
        "fr", "printed", "clear", preprocessing_profile="degraded_print")
    assert primary == "tesseract"
    assert "paddleocr" in fallbacks


def test_manual_engine_selection_never_changes_to_unknown():
    primary, fallbacks = model_router.route(
        "fr", "printed", "clear", requested="paddleocr")
    assert primary == "paddleocr"
    assert all(candidate.split(":")[0] != "paddleocr" for candidate in fallbacks)


def test_recognition_comparison_preserves_alternatives():
    comparison = recognition_comparison_service.compare([
        {"engine": "tesseract", "text": "PROVINCE", "confidence": 0.9},
        {"engine": "paddleocr", "text": "PROVENCE", "confidence": 0.8},
    ])
    assert comparison["usable_alternative_count"] == 2
    assert comparison["disagreement_count"] == 1
    assert comparison["uncertainty"] == "unknown"
    assert {item["engine"] for item in comparison["alternatives"]} == {"tesseract", "paddleocr"}


def test_evaluation_metrics_require_verified_ground_truth():
    assert character_error_rate("cat", "bat") == 0.333333
    assert word_error_rate("the cat", "the bat") == 0.5
    metrics = field_metrics([
        {"field_id": "name", "predicted": "Ana", "expected": "Ana",
         "status": "supported", "ground_truth_verified": True},
        {"field_id": "place", "predicted": None, "expected": "Paris",
         "status": "missing", "ground_truth_verified": True},
        {"field_id": "ignored", "predicted": "model guess", "expected": "other",
         "status": "supported", "ground_truth_verified": False},
    ])
    assert metrics["scored_field_count"] == 2
    assert metrics["exact_match_count"] == 1
    assert metrics["missing_field_count"] == 1
