"""Measured historical-page quality assessment and conservative profile recommendation."""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from app.services.storage import storage_service


class DocumentQualityAssessment:
    def assess_path(self, image_path: Path) -> dict:
        image = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
        if image is None:
            raise ValueError("Unable to load document image")
        height, width = image.shape[:2]
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

        laplacian = cv2.Laplacian(gray, cv2.CV_64F)
        sharpness_variance = float(laplacian.var())
        contrast_stddev = float(gray.std())
        brightness_mean = float(gray.mean())

        background = cv2.GaussianBlur(gray, (0, 0), sigmaX=max(width, height) / 12)
        illumination_delta = float(cv2.absdiff(gray, background).mean())
        illumination_stddev = float(cv2.absdiff(gray, background).std())

        border = max(2, min(width, height) // 100)
        edge_pixels = np.concatenate([
            gray[:border, :].ravel(),
            gray[-border:, :].ravel(),
            gray[:, :border].ravel(),
            gray[:, -border:].ravel(),
        ])
        border_dark_ratio = float((edge_pixels < 80).mean())
        border_brightness_delta = float(abs(edge_pixels.mean() - gray.mean()))

        median = float(np.median(gray))
        mad = float(np.median(np.abs(gray.astype(np.float32) - median)))
        estimated_noise = float(1.4826 * mad)

        dark_ratio = float((gray < 100).mean())
        ink_degradation = float(sharpness_variance < 120 or dark_ratio < 0.02)

        gray_resized = cv2.resize(gray, (min(width, 800), min(height, 800)))
        edges = cv2.Canny(gray_resized, 50, 150)
        lines = cv2.HoughLinesP(edges, 1, np.pi / 180, threshold=80,
                                 minLineLength=max(20, gray_resized.shape[1] // 8),
                                 maxLineGap=10)
        angles = []
        if lines is not None:
            for line in lines[:500]:
                coordinates = np.asarray(line).reshape(-1)[:4]
                x1, y1, x2, y2 = coordinates
                if x2 != x1:
                    angle = float(np.degrees(np.arctan2(y2 - y1, x2 - x1)))
                    if abs(angle) <= 45:
                        angles.append(angle)
        skew_angle = float(np.median(angles)) if angles else 0.0
        skew_confidence = "measured" if angles else "unavailable"

        if sharpness_variance < 120:
            blur_state = "blurred_or_low_detail"
        elif sharpness_variance < 300:
            blur_state = "moderate_detail"
        else:
            blur_state = "sharp"

        if contrast_stddev < 30:
            contrast_state = "low"
        elif contrast_stddev < 50:
            contrast_state = "medium"
        else:
            contrast_state = "high"

        if illumination_stddev > 24:
            illumination_state = "uneven"
        else:
            illumination_state = "even"

        density = dark_ratio
        if density < 0.015:
            text_likelihood = "uncertain_sparse"
        elif density > 0.50:
            text_likelihood = "uncertain_dense"
        else:
            text_likelihood = "uncertain_mixed"

        if illumination_state == "uneven":
            recommended_profile = "uneven_illumination"
        elif contrast_state == "low":
            recommended_profile = "low_contrast"
        elif blur_state == "blurred_or_low_detail" or ink_degradation > 0.5:
            recommended_profile = "degraded_print"
        elif dark_ratio > 0.20:
            recommended_profile = "structured_register"
        else:
            recommended_profile = "clean_print"

        return {
            "dimensions": {"width": width, "height": height, "pixels": width * height},
            "resolution": {"dpi": None, "status": "not_available_from_pixels"},
            "sharpness": {"laplacian_variance": round(sharpness_variance, 3),
                          "state": blur_state, "measurement": "laplacian_variance"},
            "contrast": {"stddev": round(contrast_stddev, 3), "state": contrast_state},
            "brightness": {"mean": round(brightness_mean, 3)},
            "skew": {"angle_degrees": round(skew_angle, 3),
                     "status": skew_confidence, "measurement": "hough_line_median"},
            "illumination": {"state": illumination_state,
                             "background_delta_mean": round(illumination_delta, 3),
                             "background_delta_stddev": round(illumination_stddev, 3)},
            "noise": {"estimated_mad_sigma": round(estimated_noise, 3),
                      "method": "median_absolute_deviation"},
            "ink": {"degradation_score": round(ink_degradation, 3),
                    "dark_pixel_ratio": round(dark_ratio, 5),
                    "interpretation": "heuristic"},
            "borders": {"dark_edge_ratio": round(border_dark_ratio, 5),
                        "brightness_delta": round(border_brightness_delta, 3),
                        "measurement": "outer_border_pixels"},
            "bleed_through": {"score": round(min(1.0, illumination_stddev / 60 + estimated_noise / 100), 3),
                              "interpretation": "heuristic_not_verified"},
            "layout": {"text_likelihood": text_likelihood,
                       "complexity": "uncertain_requires_manual_review",
                       "handwriting": {"prediction": "unknown",
                                       "confidence": None,
                                       "reason": "Reliable handwriting classification requires verified layout/model data"}},
            "recommended_profile": recommended_profile,
            "assessor": "opencv_historical_quality_v1",
        }

    def assess_relative(self, relative_path: str) -> dict:
        return self.assess_path(storage_service.get_file_path(relative_path))


quality_assessment = DocumentQualityAssessment()
