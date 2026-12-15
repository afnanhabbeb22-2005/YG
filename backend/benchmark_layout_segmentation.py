
from pathlib import Path
from types import SimpleNamespace

from kraken.containers import BaselineLine

import benchmark_automatic_segmentation as engine


PROJECT_ROOT = Path(__file__).resolve().parent.parent

OUTPUT_DIR = (
    PROJECT_ROOT /
    "datasets" /
    "historical_benchmark" /
    "results" /
    "FRA_002" /
    "layout_segmentation"
)


# Preserve the original Kraken segmentation function.

original_segment = engine.blla.segment


# Manually selected diagnostic regions.
# Coordinates refer to the 4608 x 3072 image.
#
# A small overlap helps preserve handwriting
# extending across the region boundary.

REGIONS = [
    {
        "name": "margin",
        "bbox": (480, 180, 1320, 3072)
    },
    {
        "name": "main_body",
        "bbox": (1220, 180, 4000, 3072)
    }
]

OWNERSHIP_BOUNDARY = 1300


def layout_segment(image, *args, **kwargs):

    if image.size != (4608, 3072):

        raise ValueError(
            "Unexpected source image dimensions"
        )

    all_lines = []

    print("\nLAYOUT-AWARE SEGMENTATION")
    print("=" * 65)

    for region in REGIONS:

        name = region["name"]

        x1, y1, x2, y2 = region["bbox"]

        cropped = image.crop(
            (x1, y1, x2, y2)
        )

        print("\nRegion:", name)
        print("Bounding box:", region["bbox"])
        print("Crop dimensions:", cropped.size)

        cropped.save(
            OUTPUT_DIR / f"{name}.png"
        )

        segmentation = original_segment(
            cropped,
            *args,
            **kwargs
        )

        accepted = 0
        rejected = 0

        for number, line in enumerate(
            segmentation.lines,
            start=1
        ):

            if not line.baseline or not line.boundary:

                rejected += 1

                continue

            baseline = [
                (
                    int(x) + x1,
                    int(y) + y1
                )
                for x, y in line.baseline
            ]

            boundary = [
                (
                    int(x) + x1,
                    int(y) + y1
                )
                for x, y in line.boundary
            ]

            if len(baseline) < 2 or len(boundary) < 3:

                rejected += 1

                continue

            # Assign each line to its region
            # using its horizontal midpoint.

            midpoint = (
                min(x for x, y in baseline) +
                max(x for x, y in baseline)
            ) / 2

            if (
                name == "margin"
                and midpoint >= OWNERSHIP_BOUNDARY
            ):

                rejected += 1

                continue

            if (
                name == "main_body"
                and midpoint < OWNERSHIP_BOUNDARY
            ):

                rejected += 1

                continue

            # Restore original full-page coordinates.

            all_lines.append(
                BaselineLine(
                    id=f"{name}_{number:03d}",
                    baseline=baseline,
                    boundary=boundary
                )
            )

            accepted += 1

        print(
            "Detected lines:",
            len(segmentation.lines)
        )

        print("Accepted lines:", accepted)
        print("Rejected lines:", rejected)

    print("\nTotal layout-aware lines:", len(all_lines))

    return SimpleNamespace(
        lines=all_lines
    )


def main():

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    # Reuse the previous evaluation code.
    # Preserve all previous benchmark files.

    engine.OUTPUT_DIR = OUTPUT_DIR

    engine.blla.segment = layout_segment

    try:

        engine.main()

    finally:

        engine.blla.segment = original_segment


if __name__ == "__main__":
    main()
