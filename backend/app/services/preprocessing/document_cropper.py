import json
from pathlib import Path
from uuid import UUID

import cv2
import numpy as np

from app.services.storage import storage_service


class DocumentCropper:

    def __init__(self):

        self.root = storage_service.root

        self.min_area_ratio = 0.03
        self.max_area_ratio = 0.95
        self.max_regions = 10

    def load_image(self, image_path: Path):

        image = cv2.imread(
            str(image_path),
            cv2.IMREAD_COLOR
        )

        if image is None:
            raise ValueError("Unable to load document image")

        return image

    def detect_regions(self, image):

        height, width = image.shape[:2]

        image_area = height * width

        gray = cv2.cvtColor(
            image,
            cv2.COLOR_BGR2GRAY
        )

        blurred = cv2.GaussianBlur(
            gray,
            (5, 5),
            0
        )

        edges = cv2.Canny(
            blurred,
            50,
            150
        )

        kernel = cv2.getStructuringElement(
            cv2.MORPH_RECT,
            (15, 15)
        )

        closed = cv2.morphologyEx(
            edges,
            cv2.MORPH_CLOSE,
            kernel
        )

        contours, _ = cv2.findContours(
            closed,
            cv2.RETR_EXTERNAL,
            cv2.CHAIN_APPROX_SIMPLE
        )

        regions = []

        for contour in contours:

            x, y, w, h = cv2.boundingRect(contour)

            area_ratio = (w * h) / image_area

            if not (
                self.min_area_ratio
                <= area_ratio
                <= self.max_area_ratio
            ):
                continue

            if w < 100 or h < 100:
                continue

            regions.append({
                "x": int(x),
                "y": int(y),
                "width": int(w),
                "height": int(h),
                "area_ratio": round(area_ratio, 4)
            })

        regions.sort(
            key=lambda region: (
                region["width"] * region["height"]
            ),
            reverse=True
        )

        return regions[:self.max_regions]
    
    def calculate_overlap(self, region_a, region_b):

        ax1 = region_a["x"]
        ay1 = region_a["y"]
        ax2 = ax1 + region_a["width"]
        ay2 = ay1 + region_a["height"]

        bx1 = region_b["x"]
        by1 = region_b["y"]
        bx2 = bx1 + region_b["width"]
        by2 = by1 + region_b["height"]

        intersection_width = max(
            0, min(ax2, bx2) - max(ax1, bx1)
        )

        intersection_height = max(
            0, min(ay2, by2) - max(ay1, by1)
        )

        intersection_area = (
            intersection_width * intersection_height
        )

        area_a = (
            region_a["width"] * region_a["height"]
        )

        area_b = (
            region_b["width"] * region_b["height"]
        )

        union_area = (
            area_a + area_b - intersection_area
        )

        iou = (
            intersection_area / union_area
            if union_area > 0 else 0
        )

        smaller_area = min(area_a, area_b)

        containment = (
            intersection_area / smaller_area
            if smaller_area > 0 else 0
        )

        return iou, containment


    def filter_overlapping_regions(self, regions):

        sorted_regions = sorted(
            regions,
            key=lambda region: (
                region["width"] * region["height"]
            ),
            reverse=True
        )

        retained_regions = []

        for candidate in sorted_regions:

            redundant = False

            for retained in retained_regions:

                iou, containment = self.calculate_overlap(
                    candidate,
                    retained
                )

                if iou >= 0.95 or containment >= 1.0:

                    redundant = True
                    break

            if not redundant:
                retained_regions.append(candidate)

        return retained_regions


    def add_padding(
        self,
        region,
        image_width,
        image_height,
        padding=25
    ):

        x1 = max(0, region["x"] - padding)
        y1 = max(0, region["y"] - padding)

        x2 = min(
            image_width,
            region["x"] + region["width"] + padding
        )

        y2 = min(
            image_height,
            region["y"] + region["height"] + padding
        )

        width = x2 - x1
        height = y2 - y1

        return {
            "x": x1,
            "y": y1,
            "width": width,
            "height": height,
            "area_ratio": round(
                (width * height) /
                (image_width * image_height),
                4
            )
        }


    def crop_page(
        self,
        page_id: UUID,
        image_path: str
    ):

        source_path = storage_service.get_file_path(
            image_path
        )

        original = self.load_image(source_path)

        height, width = original.shape[:2]

        output_directory = (
            self.root / "cropped" / str(page_id)
        )

        output_directory.mkdir(
            parents=True,
            exist_ok=True
        )

        
        regions = self.detect_regions(original)

        print(
            "Candidate regions before filtering:",
            len(regions)
        )

        regions = self.filter_overlapping_regions(
            regions
        )

        print(
            "Candidate regions after filtering:",
            len(regions)
        )

        regions = [
            self.add_padding(
                region,
                width,
                height,
                padding=25
            )
            for region in regions
        ]

        # Approximate top-to-bottom reading order
        regions.sort(
            key=lambda region: (
                region["y"],
                region["x"]
            )
        )


        fallback_used = False

        # Preserve the complete page when no
        # suitable region is detected.
        if not regions:

            fallback_used = True

            regions = [{
                "x": 0,
                "y": 0,
                "width": width,
                "height": height,
                "area_ratio": 1.0
            }]

        preview = original.copy()

        saved_regions = []

        for index, region in enumerate(
            regions,
            start=1
        ):

            x = region["x"]
            y = region["y"]
            w = region["width"]
            h = region["height"]

            cropped = original[
                y:y + h,
                x:x + w
            ]

            output_path = (
                output_directory /
                f"region_{index:03d}.png"
            )

            if not cv2.imwrite(
                str(output_path),
                cropped
            ):
                raise ValueError("Failed to save region")

            cv2.rectangle(
                preview,
                (x, y),
                (x + w, y + h),
                (0, 255, 0),
                5
            )

            cv2.putText(
                preview,
                f"Region {index}",
                (x, max(30, y - 10)),
                cv2.FONT_HERSHEY_SIMPLEX,
                1.2,
                (0, 255, 0),
                3
            )

            saved_regions.append({
                "region_number": index,
                "image_path": output_path.relative_to(
                    self.root
                ).as_posix(),
                "bbox": [
                    x,
                    y,
                    x + w,
                    y + h
                ],
                "width": w,
                "height": h,
                "area_ratio": region["area_ratio"]
            })

        preview_path = (
            output_directory /
            "detected_regions.png"
        )

        if not cv2.imwrite(
            str(preview_path),
            preview
        ):
            raise ValueError("Failed to save preview")

        
        result = {
            "page_id": str(page_id),
            "original_image": image_path,
            "original_width": width,
            "original_height": height,
            "total_regions": len(saved_regions),
            "fallback_used": fallback_used,
            "preview_path": preview_path.relative_to(
                self.root
            ).as_posix(),
            "regions": saved_regions
        }

        # Save region metadata for OCR and verification
        metadata_path = (
            output_directory / "regions.json"
        )

        temporary_path = (
            output_directory / "regions.json.tmp"
        )

        with temporary_path.open(
            "w",
            encoding="utf-8"
        ) as file:
            json.dump(
                result,
                file,
                indent=4,
                ensure_ascii=False
            )

        # Replace metadata after successful writing
        temporary_path.replace(metadata_path)

        # Identify valid regions from the current run
        valid_files = {
            Path(region["image_path"]).name
            for region in saved_regions
        }

        removed_files = []

        # Remove outdated generated crops
        for old_file in output_directory.glob(
            "region_*.png"
        ):

            if old_file.name not in valid_files:

                old_file.unlink()

                removed_files.append(
                    old_file.name
                )

        print(
            "Outdated regions removed:",
            len(removed_files)
        )

        result["metadata_path"] = (
            metadata_path.relative_to(
                self.root
            ).as_posix()
        )

        result["removed_files"] = removed_files

        return result



document_cropper = DocumentCropper()
