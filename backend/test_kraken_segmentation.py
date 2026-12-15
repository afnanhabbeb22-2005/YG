
import json
from pathlib import Path
from time import perf_counter
from importlib.metadata import version

import torch

from PIL import Image, ImageDraw
from kraken import blla


# Project configuration
PROJECT_ROOT = Path(__file__).resolve().parent.parent

STORAGE_ROOT = PROJECT_ROOT / "storage"

PAGE_ID = "63c42689-821f-414f-868b-d9678e1b409f"


INPUT_IMAGE = (
    STORAGE_ROOT /
    "cropped" /
    PAGE_ID /
    "region_001.png"
)


OUTPUT_DIR = (
    STORAGE_ROOT /
    "ocr_results" /
    PAGE_ID /
    "kraken" /
    "segmentation"
)


# CPU configuration
torch.set_num_threads(6)


def main():

    print("=" * 65)
    print("Historical Document AI - Kraken Segmentation")
    print("=" * 65)

    print("Kraken version:", version("kraken"))
    print("Device: CPU")
    print("CPU threads:", torch.get_num_threads())

    if not INPUT_IMAGE.is_file():
        raise FileNotFoundError(INPUT_IMAGE)

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    # Load the cropped historical document
    image = Image.open(INPUT_IMAGE).convert("RGB")

    print("Input image:", INPUT_IMAGE)
    print("Image dimensions:", image.size)

    # Retrieve original-page crop coordinates
    metadata_path = INPUT_IMAGE.parent / "regions.json"

    with metadata_path.open(
        "r",
        encoding="utf-8"
    ) as file:

        metadata = json.load(file)

    region = next(
        item for item in metadata["regions"]
        if item["region_number"] == 1
    )

    offset_x, offset_y = region["bbox"][:2]

    print("\nStarting neural baseline segmentation...\n")

    start_time = perf_counter()

    # Use Kraken's default segmentation model
    segmentation = blla.segment(
        image,
        text_direction="horizontal-lr",
        device="cpu"
    )

    elapsed_time = perf_counter() - start_time

    print("Baseline segmentation completed")

    # Create visual preview
    preview = image.copy()

    draw = ImageDraw.Draw(preview)

    extracted_lines = []

    for index, line in enumerate(
        segmentation.lines,
        start=1
    ):

        baseline = [
            [int(x), int(y)]
            for x, y in (line.baseline or [])
        ]

        boundary = [
            [int(x), int(y)]
            for x, y in (line.boundary or [])
        ]

        # Convert cropped coordinates into
        # original-page coordinates
        original_baseline = [
            [x + offset_x, y + offset_y]
            for x, y in baseline
        ]

        original_boundary = [
            [x + offset_x, y + offset_y]
            for x, y in boundary
        ]

        extracted_lines.append({
            "line_number": index,
            "line_id": str(line.id),
            "baseline": baseline,
            "boundary": boundary,
            "original_page_baseline": original_baseline,
            "original_page_boundary": original_boundary,
            "valid_boundary": len(boundary) >= 3
        })

        # Green polygon: text boundary
        if len(boundary) >= 3:

            draw.polygon(
                [tuple(point) for point in boundary],
                outline=(0, 255, 0),
                width=2
            )

        # Red line: text baseline
        if len(baseline) >= 2:

            draw.line(
                [tuple(point) for point in baseline],
                fill=(255, 0, 0),
                width=3
            )

            x, y = baseline[0]

            draw.text(
                (x, max(0, y - 15)),
                str(index),
                fill=(0, 0, 255)
            )

        print(
            f"Line {index:03d}: "
            f"{len(baseline)} baseline points, "
            f"{len(boundary)} boundary points"
        )

    total_lines = len(extracted_lines)

    valid_lines = sum(
        line["valid_boundary"]
        for line in extracted_lines
    )

    # Structured segmentation output
    result = {
        "page_id": PAGE_ID,
        "engine": "Kraken",
        "engine_version": version("kraken"),
        "segmentation_model": "default_blla",
        "segmentation_type": segmentation.type,
        "text_direction": "horizontal-lr",
        "device": "cpu",
        "input_image": INPUT_IMAGE.relative_to(
            STORAGE_ROOT
        ).as_posix(),
        "crop_bbox": region["bbox"],
        "image_width": image.width,
        "image_height": image.height,
        "total_lines": total_lines,
        "valid_boundary_lines": valid_lines,
        "invalid_boundary_lines": (
            total_lines - valid_lines
        ),
        "processing_time_seconds": round(
            elapsed_time, 2
        ),
        "lines": extracted_lines
    }

    json_path = (
        OUTPUT_DIR /
        "segmentation_result.json"
    )

    with json_path.open(
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            result,
            file,
            indent=4,
            ensure_ascii=False
        )

    preview_path = (
        OUTPUT_DIR /
        "segmentation_preview.png"
    )

    preview.save(preview_path)

    print("\n" + "=" * 65)
    print("KRAKEN SEGMENTATION COMPLETED")
    print("=" * 65)

    print("Total detected lines:", total_lines)
    print("Valid line boundaries:", valid_lines)

    print(
        "Invalid line boundaries:",
        total_lines - valid_lines
    )

    print(
        "Processing time:",
        round(elapsed_time, 2),
        "seconds"
    )

    print("\nGenerated files:")
    print("JSON:", json_path)
    print("Preview:", preview_path)

    if total_lines == 0:
        print("WARNING: No text lines were detected.")

    print("=" * 65)


if __name__ == "__main__":
    main()
