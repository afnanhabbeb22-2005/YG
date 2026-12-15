import cv2
import numpy as np

from app.services.quality_assessment import quality_assessment


def test_quality_assessment_returns_measured_and_heuristic_sections(tmp_path):
    image = np.full((200, 300, 3), 220, dtype=np.uint8)
    cv2.putText(image, "PROVINCE", (30, 100), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (20, 20, 20), 2)
    path = tmp_path / "sample.png"
    cv2.imwrite(str(path), image)

    result = quality_assessment.assess_path(path)

    assert result["dimensions"]["width"] == 300
    assert result["dimensions"]["height"] == 200
    assert result["sharpness"]["laplacian_variance"] >= 0
    assert result["contrast"]["stddev"] >= 0
    assert result["skew"]["angle_degrees"] is not None
    assert result["resolution"]["dpi"] is None
    assert result["layout"]["handwriting"]["prediction"] == "unknown"
    assert result["layout"]["handwriting"]["confidence"] is None
    assert result["recommended_profile"] in {
        "clean_print", "degraded_print", "low_contrast",
        "uneven_illumination", "structured_register",
    }
