from types import SimpleNamespace
from uuid import uuid4
from app.services.extraction.job_service import ExtractionJobService


def test_recognition_regions_carry_real_provenance_and_no_fabricated_geometry():
    result_id, page_id = uuid4(), uuid4()
    record = SimpleNamespace(id=result_id, text="Maria arrived", geometry=[1, 2, 50, 20],
        raw_predictions=[{"text": "Maria", "geometry": [1, 2, 20, 10], "line_id": "line-7",
                         "model_id": "local-model"}], selected_engine="paddleocr",
        model_id="page-model", engine_version="1.2")
    page = SimpleNamespace(id=page_id, page_number=1, image_path="pages/missing.png")
    segments = ExtractionJobService._segments(record, page, uuid4())
    line = next(segment for segment in segments if segment["granularity"] == "line")
    assert line["source_region_id"] == "line-7"
    assert line["recognition_result_id"] == str(result_id)
    assert line["geometry"] == [1, 2, 20, 10]
    assert line["coordinate_space"] == "original_page_pixels"
    assert line["engine"] == "paddleocr" and line["model_id"] == "page-model"
    assert line["image_dimensions"] is None
