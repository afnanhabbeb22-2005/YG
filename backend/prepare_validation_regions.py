
import json
from pathlib import Path
from PIL import Image, ImageDraw


PROJECT_ROOT = Path(__file__).resolve().parent.parent

ROOT = (
    PROJECT_ROOT /
    "datasets" /
    "historical_benchmark" /
    "independent_validation"
)

DOCUMENT_ID = "FRA_VAL_001"

IMAGE_PATH = ROOT / "images" / f"{DOCUMENT_ID}.png"

REFERENCE_PATH = (
    ROOT / "ground_truth" / f"{DOCUMENT_ID}.json"
)

OUTPUT_DIR = ROOT / "regions" / DOCUMENT_ID

# Coordinate system used during visual inspection.
PREVIEW_WIDTH = 1088
PREVIEW_HEIGHT = 1437

# Candidate reference regions:
# x_min, y_min, x_max, y_max


REFERENCE_BOXES = {
    "REF_001": (321, 105, 392, 130),
    "REF_002": (317, 141, 395, 160),
    "REF_003": (316, 181, 394, 199),
    "REF_004": (323, 231, 385, 250),
    "REF_005": (483, 105, 682, 146),
    "REF_006": (687, 105, 807, 146),
    "REF_007": (419, 165, 560, 185),
    "REF_008": (405, 218, 694, 239),
    "REF_009": (321, 283, 511, 306),
    "REF_010": (458, 305, 557, 328),
    "REF_011": (748, 303, 875, 328),
    "REF_012": (634, 329, 873, 352),
    "REF_013": (725, 880, 851, 902),
    "REF_014": (313, 940, 604, 965)
}



def main():

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    reference_data = json.loads(
        REFERENCE_PATH.read_text(
            encoding="utf-8"
        )
    )

    with Image.open(IMAGE_PATH) as source:

        image = source.convert("RGB")

    width, height = image.size

    assert (width, height) == (1297, 1714), (
        "Unexpected source image dimensions"
    )

    scale_x = width / PREVIEW_WIDTH
    scale_y = height / PREVIEW_HEIGHT

    preview = image.copy()
    draw = ImageDraw.Draw(preview)

    regions = []

    print("=" * 65)
    print("VALIDATION REFERENCE REGION MAPPING")
    print("=" * 65)

    print("Document:", DOCUMENT_ID)
    print("Image dimensions:", image.size)

    for reference in reference_data["references"]:

        reference_id = reference["id"]

        x1, y1, x2, y2 = REFERENCE_BOXES[
            reference_id
        ]

        bbox = (
            max(0, round(x1 * scale_x)),
            max(0, round(y1 * scale_y)),
            min(width, round(x2 * scale_x)),
            min(height, round(y2 * scale_y))
        )

        assert bbox[2] > bbox[0]
        assert bbox[3] > bbox[1]

        crop = image.crop(bbox)

        image_filename = f"{reference_id}.png"
        text_filename = f"{reference_id}.gt.txt"

        crop.save(
            OUTPUT_DIR / image_filename
        )

        (OUTPUT_DIR / text_filename).write_text(
            reference["text"],
            encoding="utf-8"
        )

        regions.append({
            "reference_id": reference_id,
            "reference_text": reference["text"],
            "text_type": reference["type"],
            "bbox": list(bbox),
            "crop_size": list(crop.size),
            "image_file": image_filename,
            "reference_file": text_filename,
            "alignment_verified": False,
            "transcription_verified": False
        })

        draw.rectangle(
            bbox,
            outline=(0, 255, 0),
            width=2
        )

        label = reference_id.replace("REF_", "")

        label_x = bbox[0]
        label_y = max(0, bbox[1] - 15)

        draw.rectangle(
            (
                label_x,
                label_y,
                label_x + 25,
                label_y + 14
            ),
            fill=(0, 0, 0)
        )

        draw.text(
            (label_x + 2, label_y),
            label,
            fill=(255, 255, 0)
        )

        print(
            reference_id,
            "| Crop:", crop.size,
            "| Text:", reference["text"]
        )

    preview.save(
        OUTPUT_DIR / "reference_alignment.png"
    )

    manifest = {
        "document_id": DOCUMENT_ID,
        "source_image": str(IMAGE_PATH),
        "image_dimensions": [width, height],
        "total_regions": len(regions),
        "coordinate_source": "manual_visual_estimation",
        "alignment_verified": False,
        "transcription_verified": False,
        "full_page_ground_truth": False,
        "training_overlap_verified": False,
        "regions": regions
    }

    (OUTPUT_DIR / "region_manifest.json").write_text(
        json.dumps(
            manifest,
            indent=4,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    print("\n" + "=" * 65)
    print("REFERENCE REGION MAPPING COMPLETED")
    print("=" * 65)

    print("Total reference regions:", len(regions))
    print("Generated image crops:", len(regions))
    print("Generated reference files:", len(regions))
    print("Alignment verified: False")
    print("Transcription verified: False")
    print("Output directory:", OUTPUT_DIR)

    print("=" * 65)


if __name__ == "__main__":
    main()
